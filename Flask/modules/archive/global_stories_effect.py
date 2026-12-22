"""
Flask/modules/archive/global_stories_effect.py
Effet passé des histoires « Global » (audit, addendum 110 : « l'effet passé n'est pas mesuré »). Lecture seule.

Jusqu'au 14/11/2026, les articles non situés d'un type formaient une même histoire « Global », liée à tout
(`intelligence_engine._locations_linked`) ; 138 histoires de presse actives ont été fermées ce jour-là.

Ce que les archives permettent, relevé le 15/11/2026 :
- le graphe d'OMEGA n'est pas archivé ; les scans du Trade-Bot (`tradebot_v2_observations`) archivent les directions
  sous une forme compacte (sens, force, cohérence, couche, nature de la source principale), sans les chemins : la part
  d'une histoire « Global » dans une direction ne se relit pas. Ce module ne la mesure pas ;
- la base de l'Oracle garde les histoires « Global », fermées comprises, avec leurs articles datés : leur EXPOSITION
  (combien, de quels types, combien de jours, quelle part des histoires de presse actives) se mesure ;
- le texte des analyses du moteur v1 est archivé (`tradebot_recommendations.analysis_text`) : les analyses qui CITENT le
  libellé d'une histoire « Global » se comptent. Un libellé court ou générique (« Conflict Escalation ») se trouve dans
  des textes qui n'en parlent pas : il n'est pas cherché, et il est publié comme tel (règle 8 de REGLES_DU_PROJET.md).

Sur le serveur : python -m Flask.modules.archive.global_stories_effect [fichier.json]
"""

import collections
import json
import os
import sqlite3
import sys
from datetime import date, datetime, timedelta
from typing import Dict, Iterable, List, Optional, Sequence

PRESS_TYPES = ('conflict_escalation', 'sanctions_pressure', 'diplomatic_crisis', 'social_unrest', 'energy_crisis',
               'market_shock', 'political_crisis', 'election')       # omega_graph.GEO_EVENT_TYPES et les rendez-vous
GLOBAL_NAMES = ('global',)
CLOSED_ON = date(2026, 11, 14)          # fermeture des histoires « Global » (addendum 110)
MIN_LABEL_CHARS = 20                    # en deçà, un libellé est trop court pour être cherché dans un texte


def is_global(location) -> bool:
    return str(location or '').strip().casefold() in GLOBAL_NAMES


def _day(value) -> Optional[date]:
    try:
        return datetime.fromisoformat(str(value)[:19]).date()
    except ValueError:
        return None


def generic(label: str) -> bool:
    """Libellé qu'on ne cherche pas dans un texte : trop court, ou nom d'un type (« Conflict Escalation »)."""
    text = str(label or '').strip()
    names = {t.replace('_', ' ') for t in PRESS_TYPES}
    return len(text) < MIN_LABEL_CHARS or text.casefold() in names


def exposure(events: Sequence[Dict], articles: Dict[int, int]) -> Dict:
    """Histoires de presse « Global » : nombre par type, articles, durée ; et, jour par jour, leur part des histoires
    de presse actives (une histoire est active du jour de sa création à celui de sa dernière mise à jour). `articles` :
    id → nombre d'articles liés (signaux 'rss' distincts)."""
    press = [e for e in events if e.get('type') in PRESS_TYPES]
    unplaced = [e for e in press if is_global(e.get('location'))]
    by_type = collections.Counter(e['type'] for e in unplaced)
    days_active: Dict[date, List[int]] = collections.defaultdict(lambda: [0, 0])
    for e in press:
        start, end = _day(e.get('created_at')), _day(e.get('updated_at'))
        if start is None or end is None or end < start:
            continue
        d = start
        while d <= end:
            days_active[d][1 if is_global(e.get('location')) else 0] += 1
            d += timedelta(days=1)
    with_global = sorted(d for d, (_placed, g) in days_active.items() if g)
    shares = [g / (p + g) for d, (p, g) in days_active.items() if g]
    durations = [(_day(e['updated_at']) - _day(e['created_at'])).days + 1 for e in unplaced
                 if _day(e.get('created_at')) and _day(e.get('updated_at'))]
    conflicts = sorted((e for e in unplaced if e['type'] == 'conflict_escalation'),
                       key=lambda e: -(articles.get(e['id']) or 0))
    return {
        'stories': len(unplaced), 'by_type': dict(by_type.most_common()),
        'articles': sum(articles.get(e['id']) or 0 for e in unplaced),
        'first_day': with_global[0].isoformat() if with_global else None,
        'last_day': with_global[-1].isoformat() if with_global else None,
        'days_with_global': len(with_global),
        'share_of_active_press_stories': ({'median': round(sorted(shares)[len(shares) // 2], 3),
                                           'max': round(max(shares), 3)} if shares else None),
        'median_duration_days': sorted(durations)[len(durations) // 2] if durations else None,
        # Le cas dangereux de l'addendum 110 : une histoire de conflit « Global » dans le graphe aurait poussé la
        # demande de défense des deux moteurs (conflict_demand_wiring, sans condition de lieu)
        'conflict_stories': [{'id': e['id'], 'label': e.get('label'), 'created_at': e.get('created_at'),
                              'updated_at': e.get('updated_at'), 'articles': articles.get(e['id']) or 0}
                             for e in conflicts],
        'top_stories': [{'id': e['id'], 'type': e['type'], 'label': e.get('label'),
                         'articles': articles.get(e['id']) or 0}
                        for e in sorted(unplaced, key=lambda e: -(articles.get(e['id']) or 0))[:15]],
    }


def citations(recommendations: Iterable[Dict], events: Sequence[Dict]) -> Dict:
    """Analyses du moteur v1 qui citent le libellé d'une histoire « Global » (casse ignorée), avant la fermeture.
    `recommendations` : {id, asset_id, action, created_at, analysis_text}. Les libellés génériques ne sont pas cherchés."""
    labels = {}
    skipped = set()
    for e in events:
        if e.get('type') not in PRESS_TYPES or not is_global(e.get('location')):
            continue
        label = str(e.get('label') or '').strip()
        if not label:
            continue
        if generic(label):
            skipped.add(label)
        else:
            labels.setdefault(label.casefold(), label)
    total = cited = 0
    by_asset, by_action, by_label = collections.Counter(), collections.Counter(), collections.Counter()
    for r in recommendations:
        when = _day(r.get('created_at'))
        if when is None or when > CLOSED_ON:
            continue
        total += 1
        text = str(r.get('analysis_text') or '').casefold()
        found = [orig for key, orig in labels.items() if key in text]
        if found:
            cited += 1
            by_asset[r.get('asset_id')] += 1
            by_action[r.get('action')] += 1
            for f in found:
                by_label[f] += 1
    return {'recommendations': total, 'citing': cited, 'by_asset': dict(by_asset.most_common()),
            'by_action': dict(by_action.most_common()), 'by_label': dict(by_label.most_common(20)),
            'labels_searched': len(labels), 'labels_not_searched': sorted(skipped)}


# ── Sur le serveur ────────────────────────────────────────────────────────

def oracle_rows(db_path: Optional[str] = None):
    from Flask.oracle import oracle_db
    path = db_path or oracle_db.DB_PATH
    if not os.path.exists(path):
        raise FileNotFoundError(path)              # base absente : le dire, ne pas lire une base vide
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    try:
        events = [dict(r) for r in conn.execute(
            "SELECT id, type, label, location, created_at, updated_at, status FROM events")]
        articles = {r[0]: r[1] for r in conn.execute(
            "SELECT event_id, COUNT(DISTINCT reference_id) FROM event_signals WHERE source_type = 'rss' "
            "GROUP BY event_id")}
    finally:
        conn.close()
    return events, articles


def recommendation_rows(url: str):
    import psycopg2
    import psycopg2.extras
    conn = psycopg2.connect(url)
    conn.set_session(readonly=True)
    try:
        with conn.cursor(name='global_stories', cursor_factory=psycopg2.extras.RealDictCursor) as cur:
            cur.itersize = 200
            cur.execute("SELECT id, asset_id, action, created_at, analysis_text FROM tradebot_recommendations "
                        "ORDER BY created_at")
            for row in cur:
                yield row
    finally:
        conn.close()


def run(db_path: Optional[str] = None) -> Dict:
    from Flask.modules.tradebot.omega_bulletin_runner import _database_url
    events, articles = oracle_rows(db_path)
    out = {'exposure': exposure(events, articles),
           'not_measured': ("part des histoires « Global » dans les directions d'OMEGA : ni le graphe ni les chemins "
                            "des directions ne sont archivés")}
    url = _database_url()
    if url:
        out['v1_citations'] = citations(recommendation_rows(url), events)
    else:
        out['v1_citations'] = {'error': 'DATABASE_URL introuvable'}
    return out


if __name__ == '__main__':
    result = run()
    path = sys.argv[1] if len(sys.argv) > 1 else '/tmp/global_stories_effect.json'
    with open(path, 'w', encoding='utf-8') as fh:
        json.dump(result, fh, ensure_ascii=False, indent=1, default=str)
    ex, ci = result['exposure'], result['v1_citations']
    print(json.dumps({'fichier': path,
                      'exposition': {k: ex[k] for k in ('stories', 'by_type', 'articles', 'first_day', 'last_day',
                                                        'days_with_global', 'share_of_active_press_stories',
                                                        'median_duration_days')},
                      'histoires_de_conflit': [(c['id'], c['label'], c['articles']) for c in ex['conflict_stories']][:15],
                      'analyses_v1': {k: ci.get(k) for k in ('recommendations', 'citing', 'by_action', 'error')},
                      'actifs_cites': dict(list((ci.get('by_asset') or {}).items())[:10]),
                      'non_mesure': result['not_measured']}, ensure_ascii=False, indent=1, default=str))
