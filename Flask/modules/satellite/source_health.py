"""
Santé mesurée des sources du panneau satellite (audit satellite de décembre 2026, 0.6 ; défaut B6).

Avant : la ligne « NASA GIBS (18) · NASA FIRMS (✓) · Copernicus (5) » comptait des couches déclarées ; le ✓ de FIRMS
s'affichait dès qu'une couche NASA existait, et il était vert pendant que FIRMS ne renvoyait rien.

Désormais chaque source dit ce qui a été mesuré, et quand :
- **NASA FIRMS** : la grille mondiale (Redis `map:firms:grid`, recalculée toutes les 30 min) donne, par satellite, son
  statut, son nombre de détections sur 24 h et sa dernière acquisition ; l'échec du dernier calcul (`map:firms:status`)
  est dit, même quand une grille plus ancienne est conservée ; le contrôle croisé avec Sentinel-3 SLSTR, calculé avec la
  grille, est recopié tel quel. Aucun appel à FIRMS ici (la clé a un quota).
- **EUMETView** (Sentinel-3A, 3B, MTG) : dernière observation servie dans le monde par couche (santé du service, S8).
- **NASA GIBS** : pour chaque couche du catalogue, la date de la dernière image servie, lue sur GIBS ; une série en
  retard ou arrêtée (au-delà du délai habituel du produit) ou une image non vérifiée est comptée et nommée.
- **ESA WorldCover** : tuile témoin lue sur le Planetary Computer, aux couleurs de la légende officielle (S11).
- **Copernicus** : le jeton OAuth du serveur (Redis `sat:cdse:token`, renouvelé toutes les 50 min), le dernier
  renouvellement (`sat:cdse:status`) et le dernier appel du serveur à Copernicus pour une tuile (`sat:cdse:tiles:last`,
  succès ou raison) : les tuiles passent par le serveur (audit satellite 2.1). Un jeton valide dont la dernière tuile a
  échoué est `partial`.

États : `ok` (la source répond avec des données), `partial` (une partie seulement), `failed` (échec, avec sa raison),
`unknown` (rien de mesuré pour l'instant, avec sa raison), `not_configured`. Les âges sont publiés tels quels : aucun
seuil n'en fait un état, sauf le délai habituel propre à chaque produit GIBS, relevé à son intégration (S5).
"""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from typing import Optional

OK, PARTIAL, FAILED, UNKNOWN, NOT_CONFIGURED = 'ok', 'partial', 'failed', 'unknown', 'not_configured'


def _parse(value) -> Optional[datetime]:
    """Heure ISO (avec ou sans Z, ou naïve = UTC), « 2026-12-08 13:42 » (grille FIRMS), ou secondes epoch → UTC."""
    if value is None or value == '':
        return None
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        try:
            return datetime.fromtimestamp(float(value), tz=timezone.utc)
        except (OverflowError, OSError, ValueError):
            return None
    s = str(value).strip().replace(' ', 'T', 1)
    if s.endswith('Z'):
        s = s[:-1] + '+00:00'
    try:
        t = datetime.fromisoformat(s)
    except ValueError:
        return None
    return t.replace(tzinfo=timezone.utc) if t.tzinfo is None else t.astimezone(timezone.utc)


def _iso(t: Optional[datetime]) -> Optional[str]:
    return t.strftime('%Y-%m-%dT%H:%M:%SZ') if t else None


def _age(t: Optional[datetime], now: datetime) -> Optional[int]:
    return round((now - t).total_seconds() / 60) if t else None


def _state_of(flags) -> str:
    flags = list(flags)
    if not flags:
        return UNKNOWN
    if all(flags):
        return OK
    return PARTIAL if any(flags) else FAILED


# ── NASA FIRMS ───────────────────────────────────────────────────────────────

def firms_health(grid: Optional[dict], failure: Optional[dict], key_configured: bool, now: datetime) -> dict:
    """État de FIRMS d'après la grille mondiale et la trace du dernier échec de son calcul.

    Args:
        grid: contenu de `map:firms:grid` (FeatureCollection avec `metadata`), ou None ;
        failure: contenu de `map:firms:status` ({'status': 'error', 'reason', 'detail', 'at'}), ou None ;
        key_configured: clé NASA FIRMS présente dans l'environnement du serveur web.
    """
    out = {'label': 'NASA FIRMS', 'state': UNKNOWN, 'reason': None, 'satellites': {},
           'grid_generated_at': None, 'grid_age_minutes': None, 'refresh_error': None, 'cross_check': None}
    failed = isinstance(failure, dict) and failure.get('status') == 'error'
    if failed:
        out['refresh_error'] = {k: failure.get(k) for k in ('reason', 'detail', 'at') if failure.get(k)}
    meta = (grid or {}).get('metadata') if isinstance(grid, dict) else None
    if not meta:
        if failed:
            out.update(state=FAILED, reason=f"calcul de la grille en échec : {failure.get('reason') or 'raison inconnue'}"
                       + (f" ({failure['detail']})" if failure.get('detail') else ''))
        elif not key_configured:
            out.update(state=FAILED, reason='clé NASA FIRMS absente du serveur')
        else:
            out['reason'] = "grille mondiale pas encore calculée : rien n'est mesuré"
        return out

    generated = _parse(meta.get('generated_at'))
    out.update(grid_generated_at=_iso(generated), grid_age_minutes=_age(generated, now),
               # contrôle croisé avec Sentinel-3 SLSTR (cross_check.py), publié tel quel ; il ne change pas l'état de FIRMS
               cross_check=meta.get('cross_check') or {'success': False,
                                                        'error': 'grille calculée avant le contrôle croisé'})
    latest = meta.get('latest_by_satellite')
    flags = []
    for src, st in (meta.get('sources') or {}).items():
        st = st or {}
        sat = st.get('satellite') or src
        ok = bool(st.get('success'))
        flags.append(ok)
        t = _parse((latest or {}).get(sat)) if ok else None
        entry = {'source': src, 'success': ok, 'count': st.get('count') if ok else None, 'error': st.get('error'),
                 'latest_acquisition': _iso(t), 'age_minutes': _age(t, now)}
        if ok and latest is None:
            entry['latest_reason'] = 'grille calculée avant la mesure par satellite'
        out['satellites'][sat] = entry
    state = _state_of(flags)
    if state == OK and failed:
        state = PARTIAL                       # grille conservée, mais le dernier calcul a échoué : données plus anciennes
    out['state'] = state
    if state == FAILED:
        out['reason'] = 'tous les satellites en échec'
    elif failed:
        out['reason'] = (f"dernier calcul en échec ({failure.get('reason') or 'raison inconnue'}) : grille de "
                         f"{_iso(generated) or 'date inconnue'} conservée")
    elif state == PARTIAL:
        out['reason'] = 'en échec : ' + ', '.join(s for s, e in out['satellites'].items() if not e['success'])
    return out


# ── EUMETView ────────────────────────────────────────────────────────────────

def eumetview_health(health: Optional[dict]) -> dict:
    """État d'EUMETView d'après `EUMETViewFRPService.get_health()`."""
    out = {'label': 'EUMETView (Sentinel-3, MTG)', 'state': UNKNOWN, 'reason': None, 'layers': {}}
    layers = (health or {}).get('layers') if isinstance(health, dict) else None
    if not layers:
        out['reason'] = 'santé EUMETView non lue'
        return out
    out['layers'] = layers
    out['state'] = _state_of(bool(l.get('success')) for l in layers.values())
    failed = [l.get('satellite') or code for code, l in layers.items() if not l.get('success')]
    if failed:
        out['reason'] = 'en échec ou muettes : ' + ', '.join(failed)
    return out


# ── NASA GIBS ────────────────────────────────────────────────────────────────

def gibs_health(gibs_service, layers: dict, max_workers: int = 8) -> dict:
    """Dernière image servie par GIBS pour chaque couche GIBS du catalogue (sondes en parallèle, cache du service)."""
    out = {'label': 'NASA GIBS', 'state': UNKNOWN, 'reason': None, 'layers_checked': 0, 'verified': 0,
           'stale': [], 'no_data': [], 'unverified': []}
    items = [(lid, l) for lid, l in (layers or {}).items()
             if (l.get('type') == 'gibs_wmts' or l.get('gibs_product')) and not l.get('disabled')]
    if gibs_service is None or not items:
        out['reason'] = 'aucune couche GIBS à vérifier' if gibs_service is not None else 'service GIBS absent'
        return out

    def probe(item):
        lid, layer = item
        try:
            return lid, gibs_service.get_wmts_url_for_layer(layer)
        except Exception as e:                 # une sonde qui casse n'est pas une image servie
            return lid, {'served_check': 'unverified', 'unverified_reason': e.__class__.__name__}

    with ThreadPoolExecutor(max_workers=max_workers) as pool:
        results = list(pool.map(probe, items))
    for lid, info in results:
        out['layers_checked'] += 1
        if info.get('error') == 'no_data':
            out['no_data'].append(lid)
        elif info.get('served_check') != 'verified':
            out['unverified'].append({'layer': lid, 'reason': info.get('unverified_reason')})
        else:
            out['verified'] += 1
            if info.get('stale_series'):
                out['stale'].append({'layer': lid, 'latest_date': info.get('latest_date')})
    if out['verified'] == 0:
        out.update(state=FAILED, reason='aucune image servie vérifiée' + (
            f" ({out['unverified'][0]['reason']})" if out['unverified'] and out['unverified'][0]['reason'] else ''))
    elif out['stale'] or out['no_data'] or out['unverified']:
        out['state'] = PARTIAL
        parts = []
        if out['stale']:
            parts.append(f"{len(out['stale'])} série(s) en retard ou arrêtée(s)")
        if out['no_data']:
            parts.append(f"{len(out['no_data'])} sans image")
        if out['unverified']:
            parts.append(f"{len(out['unverified'])} non vérifiée(s)")
        out['reason'] = ' ; '.join(parts)
    else:
        out['state'] = OK
    return out


# ── ESA WorldCover ───────────────────────────────────────────────────────────

def worldcover_health(resolved: Optional[dict]) -> dict:
    """État de WorldCover d'après `WorldCoverService.get_tile_template()` : tuile témoin servie aux couleurs de la
    légende, ou raison de l'échec."""
    out = {'label': 'ESA WorldCover', 'state': UNKNOWN, 'reason': None, 'checked_at': None, 'source': None,
           'vintage': None}
    if not isinstance(resolved, dict):
        out['reason'] = 'santé WorldCover non lue'
        return out
    out.update(checked_at=resolved.get('checked_at'), source=resolved.get('source'), vintage=resolved.get('vintage'))
    if resolved.get('success'):
        out['state'] = OK
    else:
        out.update(state=FAILED, reason=resolved.get('error') or 'raison inconnue')
    return out


# ── Copernicus ───────────────────────────────────────────────────────────────

def copernicus_health(configured: bool, token: Optional[dict], status: Optional[dict], now: datetime,
                      tiles: Optional[dict] = None) -> dict:
    """État de Copernicus d'après le jeton OAuth du serveur, le dernier renouvellement et le dernier appel du serveur à
    Copernicus pour une tuile (`tiles`, trace de 24 h) ; jamais le jeton lui-même."""
    last_tile = None
    if isinstance(tiles, dict) and tiles.get('at'):
        at = _parse(tiles.get('at'))
        last_tile = {'success': bool(tiles.get('success')), 'at': _iso(at), 'age_minutes': _age(at, now),
                     'error': tiles.get('error')}
    out = {'label': 'Copernicus', 'state': UNKNOWN, 'reason': None, 'token_obtained_at': None, 'token_age_minutes': None,
           'token_expires_in_minutes': None, 'last_refresh': None, 'last_tile': last_tile,
           'tiles': None if last_tile else 'aucune tuile demandée à Copernicus par le serveur depuis 24 h'}
    if not configured:
        out.update(state=NOT_CONFIGURED, reason='identifiants Copernicus absents du serveur')
        return out
    if isinstance(status, dict) and status.get('at'):
        out['last_refresh'] = {'success': bool(status.get('success')), 'at': status.get('at'), 'error': status.get('error')}
    expires = _parse((token or {}).get('expires_at')) if isinstance(token, dict) else None
    if expires is not None and expires > now:
        obtained = _parse(token.get('obtained_at'))
        out.update(state=OK, token_obtained_at=_iso(obtained), token_age_minutes=_age(obtained, now),
                   token_expires_in_minutes=round((expires - now).total_seconds() / 60))
        if last_tile and not last_tile['success']:
            out.update(state=PARTIAL, reason=f"dernière tuile demandée à Copernicus en échec ({last_tile['error']})")
        return out
    if out['last_refresh'] and not out['last_refresh']['success']:
        out.update(state=FAILED, reason=f"renouvellement du jeton en échec ({out['last_refresh']['error'] or 'raison inconnue'})")
    else:
        out['reason'] = 'aucun jeton valide en cache'
    return out


def assemble(sources: dict, now: datetime) -> dict:
    return {'success': True, 'checked_at': _iso(now), 'sources': sources}
