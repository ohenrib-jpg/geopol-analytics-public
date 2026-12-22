"""
Carte du système (décision de l'auteur du 06/11/2026) : ce qui existe, où, et qui s'en sert, pour utiliser l'existant
avant d'ajouter une couche (règle « Outils et code existants » de REGLES_DU_PROJET.md).

Relevés de la session du 06/11 qui l'ont rendue nécessaire : les scores régionaux et la table des acteurs trouvés en
fouillant, `DEPENDENCY_CHAINS` signalé par l'auteur, l'instantané Celery de la page d'accueil manqué (le compteur des
pays corrigé dans l'API de secours seulement), les cycles de Turchin rappelés par l'auteur.

La carte est GÉNÉRÉE par analyse statique du code, jamais écrite à la main :
- routes HTTP (`@x.route`), avec le fichier et la fonction ;
- clés Redis : écrivains et lecteurs (appels à get/set/setex/hset..., redis_get/redis_set, constantes de module) ; une
  clé construite (f-string) apparaît sous son motif (`flux:risk:*:*`) et est marquée « partiel » ;
- tables SQL : création (`CREATE TABLE`), colonnes ajoutées par migration (`ALTER TABLE ... ADD COLUMN`), lecteurs
  (`FROM`, `JOIN`, `INSERT INTO`, `UPDATE`) ;
- tables de référence statiques : constantes de module (dict, liste, tuple d'au moins 5 éléments) des modules dont la
  docstring cite ses sources ;
- connecteurs externes : hôtes appelés et variables d'environnement lues ;
- tâches Celery : fonctions décorées et planification (`beat_schedule` de `celery_app.py`).

Limites, dites : un nom construit à l'exécution hors f-string, une clé passée par variable non constante, une requête
SQL assemblée en morceaux échappent à l'analyse ; l'état réel du serveur (clés présentes, âge, taille) se relève par
`python -m Flask.lib.system_map --server` et complète la carte, il ne la remplace pas.

Usage :
    python -m Flask.lib.system_map --write            # Flask/lib/CARTE_DU_SYSTEME.md et Flask/lib/system_map.json
    python -m Flask.lib.system_map --find "dépendance importations région"
    python -m Flask.lib.system_map --server           # sur le serveur : état réel des clés Redis de la carte
"""

import ast
import json
import os
import re
import sys
import unicodedata
from collections import defaultdict
from typing import Dict, Iterable, List, Optional

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SCAN_DIR = 'Flask'
MD_PATH = os.path.join('Flask', 'lib', 'CARTE_DU_SYSTEME.md')      # /docs/ est exclu du dépôt (.gitignore)
JSON_PATH = os.path.join('Flask', 'lib', 'system_map.json')
MIN_REFERENCE_ITEMS = 5
MODULE_TEXT_CHARS = 600         # début de la docstring de chaque module, pour la recherche
# Recherche bilingue : beaucoup de docstrings sont en anglais. Mots courants seulement, sans « chaînes d'usage ».
SYNONYMS = {
    'acteur': 'actor', 'acteurs': 'actors', 'materiau': 'material', 'materiaux': 'materials', 'pays': 'country',
    'dependance': 'dependency', 'importation': 'import', 'importations': 'imports', 'exportation': 'export',
    'exportations': 'exports', 'region': 'region', 'regions': 'regions', 'fonds': 'fund', 'composition': 'holdings',
    'prix': 'price', 'taux': 'rate', 'defense': 'defence', 'conflit': 'conflict', 'conflits': 'conflicts',
    'election': 'election', 'elections': 'elections', 'cycle': 'cycle', 'cycles': 'cycles', 'role': 'role',
    'producteur': 'producer', 'producteurs': 'producers', 'chaine': 'chain', 'chaines': 'chains',
    'usage': 'application', 'usages': 'applications', 'avis': 'advisory', 'voyageurs': 'travel', 'cours': 'prices',
    'archive': 'archive', 'secteur': 'sector', 'secteurs': 'sectors', 'indice': 'index', 'indices': 'indices',
    'obligations': 'bonds', 'detroit': 'strait', 'detroits': 'straits', 'engrais': 'fertilizer', 'ble': 'wheat',
}

_ROUTE = re.compile(r"@(\w+)\.route\(\s*['\"]([^'\"]+)['\"](?P<rest>[^)]*)\)")
_METHODS = re.compile(r"methods\s*=\s*\[([^\]]*)\]")
_DEF = re.compile(r"^\s*(?:async\s+)?def\s+(\w+)", re.M)
_FSTRING_PART = re.compile(r"\{[^}]*\}")
_CREATE = re.compile(r"CREATE\s+(?:UNLOGGED\s+)?TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?[\"`]?([A-Za-z_][A-Za-z0-9_]*)", re.I)
_ALTER = re.compile(r"ALTER\s+TABLE\s+(?:IF\s+EXISTS\s+)?[\"`]?([A-Za-z_][A-Za-z0-9_]*)[\"`]?\s+ADD\s+(?:COLUMN\s+)?"
                    r"(?:IF\s+NOT\s+EXISTS\s+)?[\"`]?([A-Za-z_][A-Za-z0-9_]*)", re.I)
_SQL_USE = re.compile(r"\b(FROM|JOIN|INSERT\s+INTO|UPDATE|DELETE\s+FROM)\s+[\"`]?([A-Za-z_][A-Za-z0-9_]*)", re.I)
_URL = re.compile(r"https?://([A-Za-z0-9\-\.]+\.[A-Za-z]{2,})")
_ENV = re.compile(r"(?:os\.environ\.get|os\.getenv|environ\.get)\(\s*['\"]([A-Z][A-Z0-9_]+)['\"]|"
                  r"os\.environ\[\s*['\"]([A-Z][A-Z0-9_]+)['\"]\s*\]")
_SOURCE_WORDS = re.compile(r"\bsources?\b|\bréférence\b|\bmillésime\b|\bUSGS\b|\bUN\b|\bONU\b", re.I)
_SQL_NOISE = {'the', 'a', 'an', 'set', 'select', 'where', 'values', 'json', 'jsonb', 'table', 'to', 'of', 'my', 'this',
              'that', 'it', 'its', 'and', 'or', 'not', 'unnest', 'generate_series', 'information_schema', 'pg_class',
              'pg_tables', 'sqlite_master', 'lateral', 'only', 'dual'}


def _norm(text: str) -> str:
    plain = unicodedata.normalize('NFKD', text or '').encode('ascii', 'ignore').decode().lower()
    return ' '.join(re.findall(r'[a-z0-9_]+', plain))


def _rel(path: str) -> str:
    return os.path.relpath(path, ROOT).replace(os.sep, '/')


def _files(base: str) -> List[str]:
    out = []
    for d, dirs, fs in os.walk(base):
        dirs[:] = sorted(x for x in dirs if x not in ('__pycache__', 'tests', 'node_modules') and not x.startswith('.'))
        out += [os.path.join(d, f) for f in sorted(fs) if f.endswith('.py')]
    return out


def _docline(tree: Optional[ast.Module]) -> str:
    doc = ast.get_docstring(tree) if tree is not None else None
    for line in (doc or '').splitlines():
        line = line.strip()
        if line and not line.startswith(('Flask/', 'Flask.')):
            return line[:200]
    return ''


def _constants(tree: Optional[ast.Module]) -> Dict[str, str]:
    """Constantes de module en texte qui ressemblent à une clé Redis (contiennent « : »)."""
    out = {}
    for node in (tree.body if tree is not None else []):
        if isinstance(node, ast.Assign) and isinstance(node.value, ast.Constant) and isinstance(node.value.value, str):
            for t in node.targets:
                value = node.value.value
                if isinstance(t, ast.Name) and t.id.isupper() and ':' in value and ' ' not in value:
                    out[t.id] = value
        elif isinstance(node, ast.Assign) and isinstance(node.value, ast.JoinedStr):
            for t in node.targets:
                if isinstance(t, ast.Name) and t.id.isupper():
                    text = ''.join(v.value if isinstance(v, ast.Constant) else '*' for v in node.value.values)
                    if ':' in text and ' ' not in text:
                        out[t.id] = text
    return out


_KEY_SHAPE = re.compile(r"^[a-z][a-z0-9_\-\.]*:[A-Za-z0-9_\-\.\*:]*$")
# Rôle d'un appel d'après le nom de la fonction (mots du nom, séparés par « _ ») : lecture d'abord, puis écriture ;
# sinon « usage » (une aide au nom neutre, qui lit ou écrit selon le cas)
_READ_WORDS = {'get', 'read', 'load', 'fetch', 'lrange', 'llen', 'lindex', 'exists', 'ttl', 'type', 'hget',
               'hgetall', 'hmget', 'mget', 'smembers', 'scard', 'sismember', 'zrange', 'zrevrange', 'zrangebyscore',
               'zscore', 'zcard', 'hkeys', 'hlen', 'keys', 'scan', 'iter', 'rget', 'lookup'}
_WRITE_WORDS = {'set', 'setex', 'setnx', 'write', 'put', 'push', 'lpush', 'rpush', 'save', 'store', 'publish',
                'incr', 'incrby', 'add', 'zadd', 'sadd', 'expire', 'delete', 'del', 'ltrim', 'trim', 'hset', 'hmset',
                'hdel', 'srem', 'zrem', 'hincrby', 'rset', 'rs', 'stamp', 'record', 'cache', 'persist', 'append',
                'sink', 'publish'}


# Appels dont un premier argument « a:b » n'est pas une clé Redis : espaces de noms XML des flux (item.find('georss:
# point')), méthodes de texte, journaux, et l'API de l'archive des prix (source « prices:yfinance » de series_archive)
_NOT_REDIS_CALLS = {'find', 'findall', 'findtext', 'iterfind', 'startswith', 'endswith', 'split', 'rsplit', 'replace',
                    'strip', 'lstrip', 'rstrip', 'index', 'count', 'join', 'format', 'warning', 'info', 'debug',
                    'error', 'exception', 'critical', 'print', 'write', 'closes', 'rows', 'max_ts', 'latest_by_key',
                    'Source', 'compile', 'match', 'search', 'sub', 'encode', 'decode', 'partition', 'rpartition'}
_NOT_REDIS_PREFIXES = ('sqlite:',)              # sources SQLite déclarées par data_catalog


def _key_text(value: Optional[str]) -> Optional[str]:
    """Clé Redis normalisée (parties variables en « * ») ; None si le texte n'a pas la forme d'une clé."""
    if not isinstance(value, str):
        return None
    key = _FSTRING_PART.sub('*', value.strip())
    if '//' in key or ' ' in key or not _KEY_SHAPE.match(key) or key.endswith(':') \
            or key.startswith(_NOT_REDIS_PREFIXES):
        return None
    return key


def _imports(tree: Optional[ast.Module], rel_by_module: Dict[str, str]) -> Dict[str, tuple]:
    """Noms importés : alias -> ('module', fichier) ou ('name', fichier, nom d'origine)."""
    out = {}
    for node in ast.walk(tree) if tree is not None else []:
        if isinstance(node, ast.ImportFrom) and node.module:
            for a in node.names:
                sub = rel_by_module.get(f'{node.module}.{a.name}')
                if sub:                                   # from paquet import module
                    out[a.asname or a.name] = ('module', sub)
                elif node.module in rel_by_module:
                    out[a.asname or a.name] = ('name', rel_by_module[node.module], a.name)
        elif isinstance(node, ast.Import):
            for a in node.names:
                if a.name in rel_by_module:
                    out[a.asname or a.name.split('.')[-1]] = ('module', rel_by_module[a.name])
    return out


def _dict_constants(tree: Optional[ast.Module]) -> Dict[str, Dict[str, str]]:
    """Dictionnaires de module dont des valeurs ont la forme d'une clé ({'pyramid': 'maslow:{country}:pyramid'})."""
    out = {}
    for node in (tree.body if tree is not None else []):
        if isinstance(node, ast.Assign) and isinstance(node.value, ast.Dict):
            values = {k.value: v.value for k, v in zip(node.value.keys, node.value.values)
                      if isinstance(k, ast.Constant) and isinstance(v, ast.Constant) and _key_text(v.value)}
            for t in node.targets:
                if isinstance(t, ast.Name) and values:
                    out[t.id] = values
    return out


def _class_constants(tree: Optional[ast.Module]) -> Dict[str, str]:
    out = {}
    for node in ast.walk(tree) if tree is not None else []:
        if isinstance(node, ast.ClassDef):
            for item in node.body:
                if isinstance(item, ast.Assign) and isinstance(item.value, ast.Constant):
                    for t in item.targets:
                        if isinstance(t, ast.Name) and t.id.isupper() and _key_text(item.value.value):
                            out[t.id] = item.value.value
    return out


def _resolve(node, rel: str, ctx: Dict) -> set:
    """Textes de clé possibles d'une expression : littéral, f-string, constante locale ou importée, attribut de
    module ou de classe, concaténation, `.format()`, élément d'un dictionnaire de clés, variable de la portée (affectée
    ou parcourue par une boucle), appel d'une fonction qui renvoie une clé."""
    consts, imports = ctx['consts'], ctx['imports'][rel]
    if isinstance(node, ast.Constant):
        return {node.value} if isinstance(node.value, str) else set()
    if isinstance(node, ast.JoinedStr):
        return {''.join(v.value if isinstance(v, ast.Constant) else '*' for v in node.values)}
    if isinstance(node, ast.Name):
        if node.id in consts[rel]:
            return {consts[rel][node.id]}
        imp = imports.get(node.id)
        if imp and imp[0] == 'name' and imp[2] in consts.get(imp[1], {}):
            return {consts[imp[1]][imp[2]]}
        if node.id in ctx.get('scope_vars', {}):
            return set(ctx['scope_vars'][node.id])
        values = ctx['by_name'].get(node.id, set())
        return set(values) if len(values) == 1 else set()
    if isinstance(node, ast.Attribute):
        if isinstance(node.value, ast.Name):
            imp = imports.get(node.value.id)
            if imp and imp[0] == 'module' and node.attr in consts.get(imp[1], {}):
                return {consts[imp[1]][node.attr]}
            if node.value.id in ('self', 'cls') and node.attr in ctx['class_consts'][rel]:
                return {ctx['class_consts'][rel][node.attr]}
        return set()
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        return {f'{left}*' for left in _resolve(node.left, rel, ctx)}
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Mod):
        return {re.sub(r'%[sd]', '*', left) for left in _resolve(node.left, rel, ctx)}
    if isinstance(node, ast.Call):
        func = node.func
        if isinstance(func, ast.Attribute) and func.attr == 'format':
            return _resolve(func.value, rel, ctx)
        name = func.attr if isinstance(func, ast.Attribute) else (func.id if isinstance(func, ast.Name) else None)
        if name in ctx['returns'][rel]:
            return set(ctx['returns'][rel][name])
        imp = imports.get(name) if isinstance(func, ast.Name) else None
        if imp and imp[0] == 'name' and imp[2] in ctx['returns'].get(imp[1], {}):
            return set(ctx['returns'][imp[1]][imp[2]])
        return set()
    if isinstance(node, ast.Subscript) and isinstance(node.value, ast.Name):
        table = ctx['dict_consts'][rel].get(node.value.id)
        if table and isinstance(node.slice, ast.Constant) and node.slice.value in table:
            return {table[node.slice.value]}
    return set()


def _key_literals(node) -> set:
    """Textes en forme de clé d'une expression littérale (constante, f-string, ou leurs IfExp)."""
    if isinstance(node, ast.Constant) and _key_text(node.value):
        return {node.value}
    if isinstance(node, ast.JoinedStr):
        text = ''.join(v.value if isinstance(v, ast.Constant) else '*' for v in node.values)
        return {text} if _key_text(text) else set()
    if isinstance(node, ast.IfExp):
        return _key_literals(node.body) | _key_literals(node.orelse)
    return set()


def _scope_vars(scope, returns: Dict[str, set], resolve=None) -> Dict[str, set]:
    """Variables d'une portée (fonction ou module) qui reçoivent une clé : affectation d'un littéral ou de l'appel d'une
    fonction qui renvoie une clé ; boucle sur une liste de littéraux ou de tuples, écrite en place ou rangée d'abord
    dans une variable (« groups = [('flux:macro:fred:carry_rates', 'carry_rates')] ; for redis_key, g in groups »)."""
    out: Dict[str, set] = defaultdict(set)
    sequences: Dict[str, list] = {}
    body = list(ast.walk(scope))
    for node in body:
        if isinstance(node, ast.Assign):
            values = _key_literals(node.value)
            call = node.value.func if isinstance(node.value, ast.Call) else None
            fname = getattr(call, 'attr', getattr(call, 'id', None)) if call is not None else None
            values |= returns.get(fname, set()) if fname else set()
            if resolve is not None and isinstance(node.value, (ast.Call, ast.BinOp, ast.Subscript, ast.Attribute)):
                values |= {v for v in resolve(node.value) if _key_text(v)}     # KEY.format(day=...), PREFIX + x
            for t in node.targets:
                if isinstance(t, ast.Name):
                    if values:
                        out[t.id] |= values
                    if isinstance(node.value, (ast.List, ast.Tuple)):
                        sequences[t.id] = node.value.elts
                    elif isinstance(node.value, (ast.ListComp, ast.GeneratorExp, ast.SetComp)):
                        sequences[t.id] = [node.value.elt]       # [f'investo:user:{uid}:{k}' for k in KEYS]
                        out[t.id] |= _key_literals(node.value.elt)
    for node in body:
        if not isinstance(node, (ast.For, ast.comprehension)):
            continue
        elts = node.iter.elts if isinstance(node.iter, (ast.List, ast.Tuple)) else (
            sequences.get(node.iter.id, []) if isinstance(node.iter, ast.Name) else [])
        for elt in elts:
            if isinstance(node.target, ast.Name):
                out[node.target.id] |= _key_literals(elt)
            elif isinstance(node.target, ast.Tuple) and isinstance(elt, ast.Tuple):
                for t, v in zip(node.target.elts, elt.elts):
                    if isinstance(t, ast.Name):
                        out[t.id] |= _key_literals(v)
    return {k: v for k, v in out.items() if v}


def _returns(tree: Optional[ast.Module]) -> Dict[str, set]:
    """Fonctions qui renvoient une clé littérale (« def equity_history_key(book): return 'tradebot:...' »)."""
    out = {}
    for node in ast.walk(tree) if tree is not None else []:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            values = set()
            for sub in ast.walk(node):
                if isinstance(sub, ast.Return) and sub.value is not None:
                    values |= _key_literals(sub.value)
            if values:
                out[node.name] = values
    return out


def _role(func) -> str:
    name = func.attr if isinstance(func, ast.Attribute) else (func.id if isinstance(func, ast.Name) else '')
    words = set(name.lower().strip('_').split('_')) | {name.lower().strip('_')}
    if words & _READ_WORDS:
        return 'readers'
    if words & _WRITE_WORDS:
        return 'writers'
    return 'users'


def _redis_uses(tree: Optional[ast.Module], rel: str, ctx: Dict) -> List[tuple]:
    """(clé, rôle, TTL) de chaque appel dont le premier argument, ou un argument nommé « …key… », est une clé."""
    out = []
    if tree is None:
        return out
    returns = ctx['returns'][rel]

    def resolve(expr):
        return _resolve(expr, rel, dict(ctx, scope_vars={}))
    module_vars = _scope_vars(ast.Module(body=[n for n in tree.body if not isinstance(
        n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))], type_ignores=[]), returns, resolve)
    scopes = [(n, {**module_vars, **_scope_vars(n, returns, resolve)}) for n in ast.walk(tree)
              if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]
    innermost = {}
    for scope, variables in scopes:                   # ast.walk parcourt en largeur : la portée la plus interne gagne
        for sub in ast.walk(scope):
            if isinstance(sub, ast.Call):
                innermost[id(sub)] = variables
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        if getattr(node.func, 'attr', getattr(node.func, 'id', '')) in _NOT_REDIS_CALLS:
            continue
        local = dict(ctx, scope_vars=innermost.get(id(node), module_vars))
        candidates = list(node.args[:1]) + [kw.value for kw in node.keywords if kw.arg and 'key' in kw.arg.lower()]
        keys = {k for arg in candidates for k in map(_key_text, _resolve(arg, rel, local)) if k}
        if not keys:
            continue
        ttl = None
        name = getattr(node.func, 'attr', getattr(node.func, 'id', ''))
        if name == 'setex' and len(node.args) > 1:
            ttl = ast.unparse(node.args[1])[:40]
        for kw in node.keywords:
            if kw.arg in ('ttl', 'ex', 'expire', 'timeout'):
                ttl = ast.unparse(kw.value)[:40]
        out += [(key, _role(node.func), ttl) for key in sorted(keys)]
    return out


def _mentions(tree: Optional[ast.Module]) -> set:
    """Textes ayant la forme d'une clé, où qu'ils soient dans le fichier (déclarations, retours de fonction...)."""
    out = set()
    for node in ast.walk(tree) if tree is not None else []:
        if isinstance(node, ast.Constant):
            key = _key_text(node.value)
            if key:
                out.add(key)
        elif isinstance(node, ast.JoinedStr):
            key = _key_text(''.join(v.value if isinstance(v, ast.Constant) else '*' for v in node.values))
            if key:
                out.add(key)
    return out


def _references(tree: Optional[ast.Module], rel: str, doc: str, full_doc: str) -> List[Dict]:
    if tree is None or not (_SOURCE_WORDS.search(full_doc) or any(
            isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and t.id == 'REFERENCE' for t in n.targets)
            for n in tree.body)):
        return []
    out = []
    for node in tree.body:
        if not isinstance(node, (ast.Assign, ast.AnnAssign)):
            continue
        targets = node.targets if isinstance(node, ast.Assign) else [node.target]
        value = node.value
        size = len(value.keys) if isinstance(value, ast.Dict) else (
            len(value.elts) if isinstance(value, (ast.List, ast.Tuple, ast.Set)) else 0)
        for t in targets:
            if isinstance(t, ast.Name) and t.id.isupper() and size >= MIN_REFERENCE_ITEMS:
                keys = []
                if isinstance(value, ast.Dict):
                    keys = [k.value for k in value.keys[:6] if isinstance(k, ast.Constant)]
                out.append({'name': t.id, 'file': rel, 'line': node.lineno, 'size': size, 'doc': doc,
                            'sample': [str(k) for k in keys]})
    return out


def _beat(tree: Optional[ast.Module]) -> List[Dict]:
    out = []
    for node in ast.walk(tree) if tree is not None else []:
        if isinstance(node, ast.keyword) and node.arg == 'beat_schedule' and isinstance(node.value, ast.Dict):
            entries = node.value
        elif (isinstance(node, ast.Assign) and isinstance(node.value, ast.Dict)
              and any(getattr(t, 'attr', getattr(t, 'id', '')) == 'beat_schedule' for t in node.targets)):
            entries = node.value
        else:
            continue
        for k, v in zip(entries.keys, entries.values):
            if not (isinstance(k, ast.Constant) and isinstance(v, ast.Dict)):
                continue
            spec = {}
            for kk, vv in zip(v.keys, v.values):
                if isinstance(kk, ast.Constant):
                    try:
                        spec[kk.value] = ast.literal_eval(vv)
                    except Exception:
                        spec[kk.value] = ast.unparse(vv)[:80]
            out.append({'name': k.value, 'task': spec.get('task'), 'schedule': spec.get('schedule'),
                        'queue': (spec.get('options') or {}).get('queue') if isinstance(spec.get('options'), dict)
                        else None})
    return out


def _tasks(tree: Optional[ast.Module], rel: str) -> List[Dict]:
    out = []
    for node in ast.walk(tree) if tree is not None else []:
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        for dec in node.decorator_list:
            src = ast.unparse(dec)
            if re.match(r"^(?:\w+\.)?(?:task|shared_task)\b|^\w*celery\w*\.task\b|^app\.task\b", src):
                name = None
                if isinstance(dec, ast.Call):
                    for kw in dec.keywords:
                        if kw.arg == 'name' and isinstance(kw.value, ast.Constant):
                            name = kw.value.value
                module = rel[:-3].replace('/', '.')
                out.append({'name': name or f'{module}.{node.name}', 'function': node.name, 'file': rel,
                            'line': node.lineno, 'doc': (ast.get_docstring(node) or '').split('\n')[0][:160]})
                break
    return out


def scan(base: Optional[str] = None) -> Dict:
    """Carte du dépôt (déterministe : tout est trié)."""
    base = base or os.path.join(ROOT, SCAN_DIR)
    sources, trees, docs, full_docs = {}, {}, {}, {}
    for path in _files(base):
        rel = _rel(path)
        try:
            text = open(path, encoding='utf-8').read()
        except (OSError, UnicodeDecodeError):
            continue
        sources[rel] = text
        try:
            trees[rel] = ast.parse(text)
        except SyntaxError:
            trees[rel] = None
        docs[rel] = _docline(trees[rel])
        full_docs[rel] = ast.get_docstring(trees[rel]) or '' if trees[rel] is not None else ''

    consts = {rel: _constants(t) for rel, t in trees.items()}
    by_name = defaultdict(set)
    for c in consts.values():
        for name, value in c.items():
            by_name[name].add(value)
    rel_by_module = {rel[:-3].replace('/', '.').removesuffix('.__init__'): rel for rel in trees}
    ctx = {'consts': consts, 'by_name': by_name,
           'imports': {rel: _imports(t, rel_by_module) for rel, t in trees.items()},
           'dict_consts': {rel: _dict_constants(t) for rel, t in trees.items()},
           'class_consts': {rel: _class_constants(t) for rel, t in trees.items()},
           'returns': {rel: _returns(t) for rel, t in trees.items()}}

    routes, redis, tables, references, connectors, tasks, beat = [], {}, {}, [], [], [], []
    mentions: Dict[str, set] = {}

    def key_entry(key):
        pattern = _FSTRING_PART.sub('*', key)
        return redis.setdefault(pattern, {'key': pattern, 'partial': '*' in pattern, 'writers': set(),
                                          'readers': set(), 'users': set(), 'mentioned_in': set(), 'ttl': set()})

    for rel, text in sorted(sources.items()):
        tree = trees[rel]
        # Routes
        for m in _ROUTE.finditer(text):
            after = text[m.end():]
            fn = _DEF.search(after)
            methods = _METHODS.search(m.group('rest') or '')
            routes.append({'path': m.group(2), 'methods': sorted(re.findall(r"[A-Z]+", methods.group(1)))
                           if methods else ['GET'], 'function': fn.group(1) if fn else None, 'file': rel,
                           'line': text[:m.start()].count('\n') + 1})
        # Redis : appels dont un argument est une clé (analyse de l'arbre syntaxique)
        for key, role, ttl in _redis_uses(tree, rel, ctx):
            entry = key_entry(key)
            entry[role].add(rel)
            if ttl:
                entry['ttl'].add(ttl)
        mentions[rel] = _mentions(tree)
        # Tables
        for name in _CREATE.findall(text):
            tables.setdefault(name.lower(), {'table': name.lower(), 'created_in': set(), 'columns_added': set(),
                                             'used_in': set()})['created_in'].add(rel)
        for name, col in _ALTER.findall(text):
            tables.setdefault(name.lower(), {'table': name.lower(), 'created_in': set(), 'columns_added': set(),
                                             'used_in': set()})['columns_added'].add(f'{col} ({rel})')
        # Références, connecteurs, tâches
        if rel != 'Flask/lib/system_map.py':          # ses propres vocabulaires ne sont pas des références du système
            references += _references(tree, rel, docs[rel], full_docs[rel])
        if '/connectors/' in rel or rel.endswith(('_connector.py', '_client.py')) or '/clients/' in rel:
            hosts = sorted(set(_URL.findall(text)))
            envs = sorted({a or b for a, b in _ENV.findall(text)})
            connectors.append({'file': rel, 'doc': docs[rel], 'hosts': hosts, 'env': envs})
        tasks += _tasks(tree, rel)
        if rel.endswith('celery_app.py'):
            beat += _beat(tree)

    # Lecteurs des tables : seulement les noms de tables créées (pas de faux positifs « FROM the »)
    for rel, text in sources.items():
        for _verb, name in _SQL_USE.findall(text):
            name = name.lower()
            if name in tables and name not in _SQL_NOISE:
                tables[name]['used_in'].add(rel)

    # Mentions : fichiers où chaque clé connue apparaît en texte (déclaration, retour de fonction, gabarit) ; et une clé
    # sans écrivain reçoit ceux d'un motif écrit qui la couvre (« maslow:*:pyramid » écrit, « maslow:fr:pyramid » lu)
    import fnmatch
    for rel, keys in mentions.items():
        for key in keys:
            if key in redis:
                redis[key]['mentioned_in'].add(rel)
    written = [k for k, v in redis.items() if v['writers']]
    for key, entry in redis.items():
        if not entry['writers']:
            # couverte par un motif écrit (« maslow:*:pyramid »), ou motif de lecture qui couvre des clés écrites
            # (« flux:risk:* » parcouru, « flux:risk:*:* » écrit)
            via = [w for w in written if w != key and (fnmatch.fnmatchcase(key, w) or fnmatch.fnmatchcase(w, key))]
            entry['writers_via_pattern'] = sorted(via)[:5]

    def listify(d):
        return {k: (sorted(v) if isinstance(v, set) else v) for k, v in d.items()}

    return {
        'routes': sorted(routes, key=lambda r: (r['path'], r['file'])),
        'redis': [listify(redis[k]) for k in sorted(redis)],
        'tables': [listify(tables[k]) for k in sorted(tables)],
        'references': sorted(references, key=lambda r: (r['file'], r['name'])),
        'connectors': sorted(connectors, key=lambda c: c['file']),
        'tasks': sorted(tasks, key=lambda t: t['name']),
        'beat': sorted(beat, key=lambda b: b['name']),
        'module_docs': {rel: docs[rel] for rel in sorted(docs) if docs[rel]},
        'module_text': {rel: ' '.join(full_docs[rel].split())[:MODULE_TEXT_CHARS] for rel in sorted(full_docs)
                        if full_docs[rel]},
    }


# ── Recherche ────────────────────────────────────────────────────────────────────────────────────────────────────────

def _items(smap: Dict) -> Iterable[tuple]:
    docs = smap.get('module_text') or smap.get('module_docs', {})
    for r in smap['references']:
        yield 'référence', f"{r['name']} ({r['size']} entrées)", r['file'], f"{r['name']} {r['file']} " \
            f"{docs.get(r['file'], r['doc'])} {' '.join(r.get('sample', []))}"
    for k in smap['redis']:
        files = k['writers'] + k['readers']
        yield 'redis', k['key'], ', '.join(k['writers'][:2]) or '(écrivain non trouvé)', \
            f"{k['key']} {' '.join(files)} {' '.join(docs.get(f, '') for f in k['writers'])}"
    for t in smap['tables']:
        yield 'table', t['table'], ', '.join(t['created_in'][:2]), \
            f"{t['table']} {' '.join(t['created_in'])} {' '.join(docs.get(f, '') for f in t['created_in'])}"
    for r in smap['routes']:
        yield 'route', f"{'/'.join(r['methods'])} {r['path']}", f"{r['file']}:{r['line']}", \
            f"{r['path']} {r['function']} {r['file']} {docs.get(r['file'], '')}"
    for c in smap['connectors']:
        yield 'connecteur', c['file'], ', '.join(c['hosts'][:3]), f"{c['file']} {c['doc']} {' '.join(c['hosts'])}"
    for t in smap['tasks']:
        yield 'tâche', t['name'], f"{t['file']}:{t['line']}", f"{t['name']} {t['doc']} {docs.get(t['file'], '')}"


def find(smap: Dict, query: str, limit: int = 15) -> List[Dict]:
    """Éléments de la carte dont le nom, le fichier ou la docstring du module contiennent les mots de la requête
    (accents et casse ignorés ; un mot de 4 lettres ou plus compte aussi par son début : « importations » trouve
    « importation ») ; les plus complets d'abord."""
    words = [w for w in _norm(query).split() if len(w) >= 3]
    variants = [{w, SYNONYMS.get(w, w)} for w in words]

    def hit(hay, forms):
        return any(f' {f}' in hay or (len(f) >= 6 and f' {f[:-2]}' in hay) for f in forms)

    out = []
    for kind, name, where, text in _items(smap):
        hay, in_name = f' {_norm(text)} ', f' {_norm(name.replace("_", " "))} '
        matched = sum(1 for forms in variants if hit(hay, forms))
        if matched and matched * 2 >= len(variants):    # au moins la moitié des mots : sinon, rien plutôt que du bruit
            out.append({'kind': kind, 'name': name, 'where': where, 'score': matched,
                        'in_name': sum(1 for forms in variants if hit(in_name, forms))})
    # Les mots trouvés d'abord ; à égalité, les tables de référence et les données avant les routes
    out.sort(key=lambda x: (-x['score'], KIND_ORDER.get(x['kind'], 9), -x['in_name'], x['name']))
    return out[:limit]


KIND_ORDER = {'référence': 0, 'table': 1, 'redis': 2, 'connecteur': 3, 'tâche': 4, 'route': 5}


# ── Rendu ────────────────────────────────────────────────────────────────────────────────────────────────────────────

def _group(rows, key):
    g = defaultdict(list)
    for r in rows:
        g[key(r)].append(r)
    return sorted(g.items())


def _package(path: str) -> str:
    parts = path.split('/')
    return '/'.join(parts[:3]) if len(parts) > 3 else '/'.join(parts[:2])


def render_markdown(smap: Dict) -> str:
    redis_orphans = [k for k in smap['redis'] if not k['writers'] and not k.get('writers_via_pattern')]
    lines = [
        '# Carte du système', '',
        'Générée par `python -m Flask.lib.system_map --write` (analyse statique du code) : ne pas modifier à la main. '
        'Recherche : `python -m Flask.lib.system_map --find "mots"`. Limites et méthode : docstring de '
        '`Flask/lib/system_map.py`. L\'état réel des clés sur le serveur : `--server`.', '',
        f"- Routes HTTP : {len(smap['routes'])}",
        f"- Clés Redis : {len(smap['redis'])} (dont {sum(k['partial'] for k in smap['redis'])} motifs construits ; "
        f"{len(redis_orphans)} lues sans écrivain dans le dépôt)",
        f"- Tables SQL : {len(smap['tables'])}",
        f"- Tables de référence statiques : {len(smap['references'])}",
        f"- Connecteurs et clients : {len(smap['connectors'])}",
        f"- Tâches Celery : {len(smap['tasks'])} ; planifiées : {len(smap['beat'])}", '',
        '## 1. Tables de référence statiques', '',
        '| Nom | Entrées | Fichier | Module |', '|---|---|---|---|',
    ]
    for r in smap['references']:
        lines.append(f"| `{r['name']}` | {r['size']} | `{r['file']}:{r['line']}` | {r['doc'].replace('|', '/')} |")
    lines += ['', '## 2. Clés Redis', '',
              'Écrivains, lecteurs et usages neutres (une aide au nom ni de lecture ni d\'écriture) trouvés par '
              'l\'analyse de l\'arbre syntaxique ; « via » : écrite par un motif qui la couvre.', '',
              '### Clés lues sans écrivain dans le dépôt', '',
              'Lues par le code, écrites nulle part (ni directement, ni par un motif) : clé morte (une façade qui '
              'reçoit toujours « rien »), écrite par un autre service, ou forme d\'écriture que l\'analyse ne lit pas. '
              'À vérifier sur le serveur avec `--server`.', '']
    lines += [f"- `{k['key']}` : lue dans {', '.join(f'`{f}`' for f in (k['readers'] + k['users'])[:3])}"
              for k in redis_orphans] + ['']
    for pkg, rows in _group(smap['redis'], lambda k: k['key'].split(':')[0]):
        lines += [f'### `{pkg}:`', '', '| Clé | Écrivains | Lecteurs | Usages | TTL |', '|---|---|---|---|---|']
        for k in rows:
            via = k.get('writers_via_pattern') or []
            writers = ', '.join(f'`{f}`' for f in k['writers']) or (f"via `{via[0]}`" if via else '—')
            lines.append(f"| `{k['key']}`{' (partiel)' if k['partial'] else ''} | {writers} | "
                         f"{', '.join(f'`{f}`' for f in k['readers']) or '—'} | "
                         f"{', '.join(f'`{f}`' for f in k.get('users', [])) or ''} | {', '.join(k['ttl']) or ''} |")
        lines.append('')
    lines += ['## 3. Tables SQL', '', '| Table | Créée dans | Colonnes ajoutées | Utilisée dans |', '|---|---|---|---|']
    for t in smap['tables']:
        lines.append(f"| `{t['table']}` | {', '.join(f'`{f}`' for f in t['created_in'])} | "
                     f"{'; '.join(t['columns_added'])} | {len(t['used_in'])} fichier(s) |")
    lines += ['', '## 4. Connecteurs et clients externes', '',
              '| Fichier | Hôtes | Variables d\'environnement | Module |', '|---|---|---|---|']
    for c in smap['connectors']:
        lines.append(f"| `{c['file']}` | {', '.join(c['hosts'][:5])} | {', '.join(c['env'])} | "
                     f"{c['doc'].replace('|', '/')} |")
    lines += ['', '## 5. Tâches planifiées (beat)', '', '| Entrée | Tâche | Planification | File |',
              '|---|---|---|---|']
    for b in smap['beat']:
        lines.append(f"| `{b['name']}` | `{b['task']}` | `{json.dumps(b['schedule'], ensure_ascii=False)}` | "
                     f"{b['queue'] or ''} |")
    lines += ['', '## 6. Routes HTTP', '']
    for pkg, rows in _group(smap['routes'], lambda r: _package(r['file'])):
        lines += [f'### `{pkg}`', '', '| Méthodes | Route | Fonction | Fichier |', '|---|---|---|---|']
        for r in rows:
            lines.append(f"| {'/'.join(r['methods'])} | `{r['path']}` | `{r['function']}` | "
                         f"`{r['file']}:{r['line']}` |")
        lines.append('')
    lines += ['## 7. Tâches Celery', '', '| Nom | Fichier | Rôle |', '|---|---|---|']
    for t in smap['tasks']:
        lines.append(f"| `{t['name']}` | `{t['file']}:{t['line']}` | {t['doc'].replace('|', '/')} |")
    return '\n'.join(lines) + '\n'


def write(smap: Optional[Dict] = None) -> Dict:
    smap = smap or scan()
    with open(os.path.join(ROOT, MD_PATH), 'w', encoding='utf-8') as f:
        f.write(render_markdown(smap))
    with open(os.path.join(ROOT, JSON_PATH), 'w', encoding='utf-8') as f:
        # Sans les textes des modules (la recherche relit le code) : la carte versionnée reste une liste d'éléments
        kept = {k: v for k, v in smap.items() if k not in ('module_text', 'module_docs')}
        json.dump(kept, f, ensure_ascii=False, indent=1, sort_keys=True)
        f.write('\n')
    return smap


def drift(smap: Dict, committed: Dict) -> Dict[str, List[str]]:
    """Éléments apparus ou disparus depuis la carte versionnée (routes, clés, tables, références, tâches)."""
    def names(m):
        return {'routes': {f"{r['path']} {r['file']}" for r in m.get('routes', [])},
                'redis': {k['key'] for k in m.get('redis', [])},
                'tables': {t['table'] for t in m.get('tables', [])},
                'references': {f"{r['file']}:{r['name']}" for r in m.get('references', [])},
                'tasks': {t['name'] for t in m.get('tasks', [])}}
    now, before = names(smap), names(committed)
    out = {}
    for section in now:
        added, removed = sorted(now[section] - before[section]), sorted(before[section] - now[section])
        if added or removed:
            out[section] = [f'+ {x}' for x in added] + [f'- {x}' for x in removed]
    return out


def server_state(smap: Dict, client=None) -> Dict:
    """État réel des clés de la carte dans Redis : présence, type, TTL, nombre de clés d'un motif. Lecture seule."""
    if client is None:
        import redis
        client = redis.from_url(os.environ.get('REDIS_URL', 'redis://localhost:6379/0'), decode_responses=True)
    out = {}
    for k in smap['redis']:
        key = k['key']
        try:
            if k['partial']:
                found = [x for _, x in zip(range(500), client.scan_iter(match=key, count=500))]
                out[key] = {'matches': len(found), 'capped': len(found) == 500}
            else:
                out[key] = {'present': bool(client.exists(key)), 'type': client.type(key), 'ttl': client.ttl(key)}
        except Exception as exc:
            out[key] = {'error': f'{type(exc).__name__}: {exc}'[:120]}
    return out


def main(argv: List[str]) -> int:
    if '--write' in argv:
        smap = write()
        print(f"carte écrite : {len(smap['routes'])} routes, {len(smap['redis'])} clés, {len(smap['tables'])} tables, "
              f"{len(smap['references'])} références, {len(smap['connectors'])} connecteurs, "
              f"{len(smap['tasks'])} tâches")
        return 0
    if '--find' in argv:
        query = ' '.join(argv[argv.index('--find') + 1:])
        results = find(scan(), query)
        for r in results:
            print(f"[{r['kind']}] {r['name']} — {r['where']} (score {r['score']})")
        if not results:
            print('aucun élément de la carte ne correspond : rien de tel dans le code, ou d\'autres mots')
        return 0
    if '--server' in argv:
        print(json.dumps(server_state(scan()), ensure_ascii=False, indent=1))
        return 0
    print(__doc__)
    return 1


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
