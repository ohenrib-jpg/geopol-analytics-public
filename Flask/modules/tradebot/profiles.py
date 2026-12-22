"""
Profils de capacité des deux carnets du Trade-Bot (décisions de l'auteur du 11/11/2026, addendum 105).

Un profil règle la capacité d'un carnet, jamais l'audace d'un pari : le risque par position (0,5 % du capital), les
stops et le plafond par moteur dominant d'OMEGA (concentration.MAX_PER_DRIVER) ne changent pas.

- Prudent   : 8 positions au plus, 35 % du capital investi.
- Équilibre : 12 positions, 50 % (le réglage en vigueur avant les profils).
- Offensif  : 16 positions, 75 %, dans le sens d'une vague déclarée par l'administrateur (haussière ou baissière).

« Prendre la vague » : la capacité offensive au-delà de l'équilibre ne sert qu'aux paris dans le sens de la vague (achat
en vague haussière, vente en vague baissière) ET exploitables par la forme de leur propre tendance (`exploitable`) ; tout
autre pari garde les plafonds de l'équilibre, comptés sur toutes les positions. Le système vend presque toujours : un
profil offensif aveugle au sens multiplierait les ventes contre une vague haussière.

Le profil est un réglage de l'administrateur (bouton de la page du Trade-Bot), écrit dans Redis et journalisé
(`tradebot_audit_log`, événement `profile_switch`) : il touche les deux carnets de la même façon. Sans réglage écrit,
le profil est l'équilibre, et la lecture le dit (`set_by: None`) ; un réglage illisible le dit aussi. Le détecteur de
vague (market_wave.py) publie son état en observation : il ne bascule rien tant que l'auteur ne l'a pas décidé.
"""

import json
import logging
from datetime import datetime, timezone
from typing import Optional

logger = logging.getLogger(__name__)

KEY = 'tradebot:profile'

PROFILES = {
    'prudent': {'label': 'Prudent', 'max_positions': 8, 'max_invested_pct': 0.35},
    'equilibre': {'label': 'Équilibre', 'max_positions': 12, 'max_invested_pct': 0.50},
    'offensif': {'label': 'Offensif', 'max_positions': 16, 'max_invested_pct': 0.75},
}
DEFAULT = 'equilibre'
# Profil donné au LLM de l'analyse manuelle (config.RISK_PROFILES) : celui des carnets (un seul contrôle, décision de
# l'auteur du 11/11/2026). Les décisions automatiques du v1 gardent « moderate » (le v2 n'a pas de profil de LLM).
LLM_PROFILE = {'prudent': 'conservative', 'equilibre': 'moderate', 'offensif': 'aggressive'}
WAVES = ('haussiere', 'baissiere')
# Vagues qu'un profil offensif peut déclarer : la haussière seule (décision de l'auteur du 11/11/2026, addendum 105).
# L'étude de validation (wave_study.py) a montré qu'après une vague baissière confirmée les marchés ont plutôt rebondi
# (ACWI à 60 séances : +3,2 % au-dessus de la médiane, intervalle excluant 0) : plus de ventes dans une baisse confirmée
# aurait parié contre le rebond. Un réglage « baissière » déjà écrit se lit comme illisible : équilibre appliqué.
ALLOWED_WAVES = ('haussiere',)

# Valeur exploitable (décision de l'auteur du 11/11/2026 : « formes des trend, SMA20 et ratio S/R ») : le cours du bon
# côté de sa moyenne de 20 séances, et un ratio gain / risque jusqu'aux niveaux techniques au moins égal à ce seuil
# (distance à la résistance / distance au support pour un achat, l'inverse pour une vente). Seuil à valider par l'auteur.
MIN_SR_RATIO = 1.5


def read(rc) -> dict:
    """Profil en vigueur : {'profile', 'wave', 'set_at', 'set_by', 'status'}. Sans réglage : l'équilibre, dit comme tel."""
    try:
        raw = rc.get(KEY) if rc is not None else None
    except Exception as e:
        logger.warning("[TRADEBOT] Profil illisible, équilibre appliqué : %s", e)
        return {'profile': DEFAULT, 'wave': None, 'set_at': None, 'set_by': None, 'status': 'illisible'}
    if not raw:
        return {'profile': DEFAULT, 'wave': None, 'set_at': None, 'set_by': None, 'status': 'non_regle'}
    try:
        state = json.loads(raw)
        profile = state.get('profile')
        if profile not in PROFILES:
            raise ValueError(f'profil inconnu {profile!r}')
        wave = state.get('wave') if profile == 'offensif' and state.get('wave') in ALLOWED_WAVES else None
        if profile == 'offensif' and wave is None:
            raise ValueError('profil offensif sans vague')
        return {'profile': profile, 'wave': wave, 'set_at': state.get('set_at'), 'set_by': state.get('set_by'),
                'status': 'regle'}
    except (TypeError, ValueError) as e:
        logger.warning("[TRADEBOT] Profil illisible, équilibre appliqué : %s", e)
        return {'profile': DEFAULT, 'wave': None, 'set_at': None, 'set_by': None, 'status': 'illisible'}


def write(rc, profile: str, wave: Optional[str], set_by: str, now: Optional[datetime] = None) -> dict:
    """Écrit le réglage (sans expiration). Un profil offensif exige une vague ; les autres n'en portent pas."""
    if profile not in PROFILES:
        raise ValueError(f'profil inconnu : {profile}')
    if profile == 'offensif' and wave not in ALLOWED_WAVES:
        raise ValueError('un profil offensif se déclare avec une vague haussière (la vague baissière est retirée : '
                         'l\'étude de validation a montré un rebond après une baisse confirmée, addendum 105)')
    state = {'profile': profile, 'wave': wave if profile == 'offensif' else None,
             'set_at': (now or datetime.now(timezone.utc)).isoformat(), 'set_by': set_by}
    rc.set(KEY, json.dumps(state))
    return state


def load(rc=None) -> dict:
    try:
        if rc is None:
            from Flask.utils.redis_cache import redis_conn
            rc = redis_conn()
    except Exception as e:
        logger.warning("[TRADEBOT] Redis indisponible pour le profil, équilibre appliqué : %s", e)
        rc = None
    return read(rc)


def load_ta(asset_id: Optional[str], rc=None) -> Optional[dict]:
    """Analyse technique fraîche de l'actif (ta:summary, archive des prix), ou None : absente, périmée ou illisible."""
    if not asset_id:
        return None
    try:
        from Flask.modules.archive.technical import REDIS_KEY, is_fresh
        from .config import get_ta_summary_symbols
        if rc is None:
            from Flask.utils.redis_cache import redis_conn
            rc = redis_conn()
        raw = rc.get(REDIS_KEY) if rc is not None else None
        summary = json.loads(raw) if raw else {}
        entry = (summary.get('assets') or {}).get(get_ta_summary_symbols().get(asset_id, asset_id))
        return entry if is_fresh(entry) else None
    except Exception as e:
        logger.warning("[TRADEBOT] Analyse technique de %s illisible : %s", asset_id, e)
        return None


def side(action: str) -> int:
    return 1 if str(action).upper() == 'BUY' else -1 if str(action).upper() == 'SELL' else 0


def in_wave(action: str, wave: Optional[str]) -> bool:
    return (wave == 'haussiere' and side(action) > 0) or (wave == 'baissiere' and side(action) < 0)


def _measured(level) -> bool:
    return isinstance(level, dict) and level.get('distance_pct') is not None


def exploitable(action: str, ta: Optional[dict]) -> tuple:
    """(bool, raison) : le pari suit-il la forme de la tendance de son actif ? Il n'est lu que pour un pari dans le sens
    de la vague (limits). Une mesure absente (SMA20, niveaux techniques, analyse périmée) ne l'établit pas (règle 8).

    Cassure (décision de l'auteur du 11/11/2026) : un achat dont le cours dépasse toutes les résistances détectées (un
    support mesuré, aucune résistance au-dessus), ou une vente dont le cours est passé sous tous les supports (une
    résistance mesurée, aucun support en dessous), n'a pas de ratio : la cassure dans le sens de la vague est exploitable
    sans lui, la SMA20 restant exigée. Sans aucun niveau mesuré, rien n'est établi."""
    if not isinstance(ta, dict):
        return False, 'analyse technique absente ou périmée'
    price, sma20 = ta.get('price'), ta.get('sma20')
    sr = ta.get('support_resistance') or {}
    support, resistance = sr.get('nearest_support'), sr.get('nearest_resistance')
    if price is None or sma20 is None:
        return False, 'SMA20 non mesurée'
    s = side(action)
    if s == 0:
        return False, 'pari sans sens'
    if (price > sma20) != (s > 0) or price == sma20:
        return False, 'cours du mauvais côté de la SMA20'
    has_s, has_r = _measured(support), _measured(resistance)
    if s > 0 and has_s and not has_r:
        return True, 'cassure : cours au-dessus de toutes les résistances détectées'
    if s < 0 and has_r and not has_s:
        return True, 'cassure : cours sous tous les supports détectés'
    if not has_s or not has_r:
        return False, 'support ou résistance non mesuré'
    down, up = abs(float(support['distance_pct'])), abs(float(resistance['distance_pct']))
    ratio = (up / down if down else None) if s > 0 else (down / up if up else None)
    if ratio is None or ratio < MIN_SR_RATIO:
        return False, f'ratio S/R {ratio if ratio is None else round(ratio, 2)} < {MIN_SR_RATIO}'
    return True, f'ratio S/R {ratio:.2f}'


def limits(state: dict, action: Optional[str], ta_loader=None) -> dict:
    """Plafonds applicables à un pari : {'max_positions', 'max_invested_pct', 'profile', 'why'}. En profil offensif,
    seul un pari dans le sens de la vague et exploitable reçoit la capacité offensive ; les autres, l'équilibre.
    ta_loader() rend l'analyse technique de l'actif ; elle n'est lue que pour un pari dans le sens de la vague."""
    profile = state.get('profile') if state.get('profile') in PROFILES else DEFAULT
    if profile == 'offensif':
        if not in_wave(action, state.get('wave')):
            return dict(PROFILES[DEFAULT], profile=DEFAULT, why='pari hors du sens de la vague')
        ok, why = exploitable(action, ta_loader() if ta_loader else None)
        if not ok:
            return dict(PROFILES[DEFAULT], profile=DEFAULT, why=f'valeur non exploitable : {why}')
        return dict(PROFILES['offensif'], profile='offensif', why=why)
    return dict(PROFILES[profile], profile=profile, why=None)
