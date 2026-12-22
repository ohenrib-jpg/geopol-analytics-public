"""
Chaîne des alertes économiques : catalogue des indicateurs « alertables », lecture de leur valeur, évaluation
des conditions, boucle de vérification. Sans Flask, Celery ni SMTP : testable avec un faux Redis.

Audit /map (alertes) — pourquoi AUCUNE alerte du module économique n'avait jamais déclenché :
  1. le formulaire acceptait une condition vide (champ caché, non contrôlé) : l'alerte « OR » de production
     avait `condition: ""` et ne pouvait rien évaluer ;
  2. la tâche ne transmettait pas le cours précédent à l'évaluation : « Hausse % », « Baisse % » et
     « Variation abs » (3 conditions sur 5) ne pouvaient JAMAIS se déclencher ; pour les indices, elle lisait
     `previous_close` alors que le connecteur écrit `previous_price` ;
  3. le formulaire proposait 18 indicateurs, dont 10 (forex, crypto, macro) que la tâche ne savait pas lire :
     ces alertes étaient ignorées en silence (log `debug`) ;
  4. aucune trace n'était gardée : impossible de savoir pourquoi une alerte ne partait pas.

Ici, le catalogue est UNIQUE : le formulaire n'offre que ce que la tâche sait lire (l'API /economic/api/alerts/indicators
le sert), le serveur refuse une alerte incomplète, et chaque vérification laisse sa trace (`last_checked_at`,
`last_value`, `last_status`) affichée sur la carte de l'alerte.
"""

import json
import math
from collections import Counter
from datetime import datetime
from typing import Callable, Dict, List, Optional, Tuple

# ── Catalogue ────────────────────────────────────────────────────────────────
# (id, libellé, type, symbole yFinance) — cours lus dans Redis : flux:prices:yf:all_materials (matières) et
# flux:prices:yf:all_indices (indices, devises, cryptos), alimentés par precompute_flux_prices (2 h).
_MARKET = [
    ('sp500', 'S&P 500', 'index', '^GSPC'), ('nasdaq', 'Nasdaq Composite', 'index', '^IXIC'),
    ('dow', 'Dow Jones', 'index', '^DJI'), ('cac40', 'CAC 40', 'index', '^FCHI'),
    ('dax', 'DAX', 'index', '^GDAXI'), ('ftse', 'FTSE 100', 'index', '^FTSE'),
    ('nikkei', 'Nikkei 225', 'index', '^N225'), ('shanghai', 'Shanghai Composite', 'index', '000001.SS'),
    ('hang_seng', 'Hang Seng', 'index', '^HSI'),
    ('brent', 'Pétrole Brent', 'commodity', 'BZ=F'), ('wti', 'Pétrole WTI', 'commodity', 'CL=F'),
    ('natural_gas', 'Gaz naturel', 'commodity', 'NG=F'),
    ('gold', 'Or', 'commodity', 'GC=F'), ('silver', 'Argent', 'commodity', 'SI=F'),
    ('platinum', 'Platine', 'commodity', 'PL=F'), ('palladium', 'Palladium', 'commodity', 'PA=F'),
    ('copper', 'Cuivre', 'commodity', 'HG=F'), ('uranium', 'Uranium (ETF URA)', 'commodity', 'URA'),
    ('lithium', 'Lithium (ETF LIT)', 'commodity', 'LIT'), ('rare_earth', 'Terres rares (ETF REMX)', 'commodity', 'REMX'),
    ('wheat', 'Blé', 'commodity', 'ZW=F'), ('corn', 'Maïs', 'commodity', 'ZC=F'),
    ('soybean', 'Soja', 'commodity', 'ZS=F'), ('cocoa', 'Cacao', 'commodity', 'CC=F'),
    ('coffee', 'Café', 'commodity', 'KC=F'), ('cotton', 'Coton', 'commodity', 'CT=F'),
    ('eur_usd', 'EUR/USD', 'forex', 'EURUSD=X'), ('eur_gbp', 'EUR/GBP', 'forex', 'EURGBP=X'),
    ('eur_jpy', 'EUR/JPY', 'forex', 'EURJPY=X'),
    ('bitcoin', 'Bitcoin', 'crypto', 'BTC-USD'), ('ethereum', 'Ethereum', 'crypto', 'ETH-USD'),
    ('solana', 'Solana', 'crypto', 'SOL-USD'), ('bnb', 'BNB', 'crypto', 'BNB-USD'),
    ('xrp', 'XRP', 'crypto', 'XRP-USD'), ('cardano', 'Cardano', 'crypto', 'ADA-USD'),
    ('polkadot', 'Polkadot', 'crypto', 'DOT-USD'),
]

# Identifiants hérités (anciennes alertes) : toujours lus, plus proposés
LEGACY_SYMBOLS = {
    'gas_us': 'NG=F',
    'COPPER': 'commodity_av_COPPER', 'ALUMINUM': 'commodity_av_ALUMINUM',
    'NICKEL': 'commodity_av_NICKEL', 'ZINC': 'commodity_av_ZINC',
}

# Scores Quant Lab : id → (clé Redis, champ — notation pointée 'cpi.score' → data['cpi']['score'])
_QUANT = [
    ('carry_cpi', 'Carry trade — indice CPI', 'economic:carry_trade:signals', 'cpi.score'),
    ('cascade_cci', 'Cascade — indice CCI', 'economic:cascade_index:signals', 'cci.score'),
    ('correlation_score', 'Corrélations — nombre de signaux', 'economic:correlations:signals', 'signal_count'),
    ('market_regime', 'Régime de marché — score composite', 'economic:market_regime:signals', 'composite_score'),
    ('breadth_bsi', 'Largeur de marché — BSI', 'economic:breadth:signals', 'bsi.score'),
    ('refuge_rfi', 'Flux refuge — RFI', 'economic:refuge_flow:signals', 'rfi.score'),
    ('concentration', 'Concentration de marché', 'economic:concentration:signals', 'concentration_score.score'),
    ('logistics_lsi', 'Stress logistique — LSI', 'economic:logistics_stress:signals', 'score'),
    ('fear_greed', 'Peur & cupidité — actions', 'economic:market_fear_greed:latest', 'value'),
    ('fear_greed_crypto', 'Peur & cupidité — crypto', 'economic:fear_greed:latest', 'value'),
    ('icr_index', 'Indice du coût réel (France)', 'economic:icr:FR:signals', 'icr_index'),
    # Taux d'effort : borne haute de l'intervalle (enquête HBS revalorisée, revenus EU-SILC)
    ('csp_effort_smic', "Taux d'effort — 1er quintile de revenu (borne haute)", 'economic:icr:FR:effort:quintiles',
     'quintiles.QU1.effort_high'),
    ('csp_effort_median', "Taux d'effort — 3e quintile (médian, borne haute)", 'economic:icr:FR:effort:quintiles',
     'quintiles.QU3.effort_high'),
    ('bond_equity_divergence', 'Divergence obligations / actions', 'economic:bond_equity_divergence:signals', 'score'),
    ('pattern_concordance', 'Concordance de patterns', 'pattern:concordance:latest', 'top_concordance'),
]

INDICATOR_SYMBOLS: Dict[str, str] = {i: s for i, _l, _t, s in _MARKET}
INDICATOR_SYMBOLS.update(LEGACY_SYMBOLS)
QUANT_INDICATORS: Dict[str, Tuple[str, str]] = {i: (k, f) for i, _l, k, f in _QUANT}

# Catalogue servi au formulaire (GET /economic/api/alerts/indicators) : uniquement ce que la tâche sait lire
TYPE_LABELS = {'index': 'Indices boursiers', 'commodity': 'Matières premières', 'forex': 'Devises',
               'crypto': 'Cryptomonnaies', 'quant': 'Indicateurs Quant Lab'}
INDICATORS: List[dict] = (
    [{'id': i, 'label': l, 'type': t} for i, l, t, _s in _MARKET]
    + [{'id': i, 'label': l, 'type': 'quant'} for i, l, _k, _f in _QUANT]
)
INDICATOR_TYPE: Dict[str, str] = {d['id']: d['type'] for d in INDICATORS}

# ── Conditions ───────────────────────────────────────────────────────────────
OFFERED_CONDITIONS = ('>', '<', 'increase_pct', 'decrease_pct', 'change_abs')
VALID_CONDITIONS = OFFERED_CONDITIONS + ('change_pct', 'increase_abs', 'decrease_abs')
NEEDS_REFERENCE = frozenset(c for c in VALID_CONDITIONS if c not in ('>', '<'))

STATUS_TRIGGERED, STATUS_NOT_MET, STATUS_NO_VALUE = 'triggered', 'not_met', 'no_value'
STATUS_NO_REFERENCE, STATUS_INVALID, STATUS_COOLDOWN = 'no_reference', 'invalid', 'cooldown'

MAX_NAME_LEN, MAX_DESCRIPTION_LEN = 80, 300
MAX_ECONOMIC_ALERTS_PER_USER = 10
COOLDOWN_HOURS = 4          # une même alerte ne se redéclenche pas avant ce délai (cours volatils)


def evaluate_condition(condition: str, threshold: float, current: float,
                       previous: Optional[float]) -> Optional[bool]:
    """True / False ; None si la condition exige un cours de référence que l'on n'a pas (ou est inconnue)."""
    if condition == '>':
        return current > threshold
    if condition == '<':
        return current < threshold
    if condition not in VALID_CONDITIONS or previous is None:
        return None
    if condition == 'change_abs':
        return abs(current - previous) > threshold
    if condition == 'increase_abs':
        return (current - previous) > threshold
    if condition == 'decrease_abs':
        return (previous - current) > threshold
    if previous == 0:
        return None
    if condition == 'change_pct':
        return abs((current - previous) / previous) * 100 > threshold
    if condition == 'increase_pct':
        return ((current - previous) / previous) * 100 > threshold
    return ((previous - current) / previous) * 100 > threshold          # decrease_pct


def validate_alert_payload(data: dict) -> Tuple[bool, object]:
    """Valide le corps d'une création / modification. (True, champs normalisés) ou (False, message)."""
    if not isinstance(data, dict):
        return False, 'Corps JSON manquant'
    name = ' '.join(str(data.get('name') or '').split())
    if not name:
        return False, "Donnez un nom à l'alerte"
    if len(name) > MAX_NAME_LEN:
        return False, f'Nom trop long ({MAX_NAME_LEN} caractères maximum)'
    description = str(data.get('description') or '').strip()
    if len(description) > MAX_DESCRIPTION_LEN:
        return False, f'Description trop longue ({MAX_DESCRIPTION_LEN} caractères maximum)'
    indicator_id = str(data.get('indicator_id') or '').strip()
    if indicator_id not in INDICATOR_TYPE:
        return False, "Choisissez un indicateur dans la liste : celui-ci ne peut pas être surveillé"
    condition = str(data.get('condition') or '').strip()
    if condition not in VALID_CONDITIONS:
        return False, "Choisissez une condition (supérieur à, inférieur à, hausse %, baisse %, variation)"
    try:
        threshold = float(data.get('threshold'))
    except (TypeError, ValueError):
        return False, 'Seuil numérique requis'
    if not math.isfinite(threshold):
        return False, 'Seuil numérique requis'
    if condition not in ('>', '<') and threshold <= 0:
        return False, 'Le seuil d\'une variation doit être strictement positif'
    return True, {
        'name': name, 'description': description, 'indicator_id': indicator_id,
        'indicator_type': INDICATOR_TYPE[indicator_id], 'condition': condition, 'threshold': threshold,
        'threshold_type': 'percentage' if condition.endswith('_pct') else 'absolute',
        'active': bool(data.get('active', True)),
    }


# ── Lecture des valeurs ──────────────────────────────────────────────────────

def _num(*vals) -> Optional[float]:
    for v in vals:
        if isinstance(v, bool) or v is None:
            continue
        try:
            f = float(v)
        except (TypeError, ValueError):
            continue
        if math.isfinite(f):
            return f
    return None


def _load(redis_client, key):
    try:
        raw = redis_client.get(key)
        if not raw:
            return None
        data = json.loads(raw) if isinstance(raw, (str, bytes)) else raw
        return data.get('data', data) if isinstance(data, dict) else None
    except Exception:
        return None


def _item_values(item: dict) -> Tuple[Optional[float], Optional[float]]:
    """(cours, cours précédent) d'une entrée du cache yFinance. Le connecteur écrit `previous_price` ; à défaut,
    le cours précédent est reconstitué depuis `change_percent`."""
    current = _num(item.get('current_price'), item.get('price'))
    previous = _num(item.get('previous_close'), item.get('previous_price'))
    if current is not None and previous is None:
        pct = _num(item.get('change_percent'))
        if pct is not None and pct > -100:
            previous = current / (1 + pct / 100)
    return current, previous


def resolve_value(indicator_id: str, redis_client) -> Tuple[Optional[float], Optional[float]]:
    """(valeur courante, valeur précédente) d'un indicateur, lue dans Redis ; (None, None) si illisible."""
    quant = QUANT_INDICATORS.get(indicator_id)
    if quant:
        key, field = quant
        val = _load_raw(redis_client, key)
        for part in field.split('.'):
            val = val.get(part) if isinstance(val, dict) else None
        return _num(val), None

    symbol = INDICATOR_SYMBOLS.get(indicator_id)
    if not symbol:
        return None, None

    if symbol.startswith('commodity_av_'):                       # repli Alpha Vantage (valeur seule)
        data = _load(redis_client, 'flux:prices:av:' + symbol[len('commodity_av_'):])
        return (_num(data.get('price'), data.get('value')) if data else None), None

    for key, bucket in (('flux:prices:yf:all_materials', 'commodities'), ('flux:prices:yf:all_indices', 'indices')):
        data = _load(redis_client, key)
        group = (data.get(bucket, data) if data else None)
        item = group.get(symbol) if isinstance(group, dict) else None
        if isinstance(item, dict):
            current, previous = _item_values(item)
            if current is not None:
                return current, previous
    return None, None


def _load_raw(redis_client, key):
    """Comme _load, mais sans dérouler la clé `data` : les scores Quant Lab sont stockés à plat."""
    try:
        raw = redis_client.get(key)
        if not raw:
            return None
        return json.loads(raw) if isinstance(raw, (str, bytes)) else raw
    except Exception:
        return None


# ── Boucle de vérification ───────────────────────────────────────────────────

def check_alert(alert, current: Optional[float], previous: Optional[float], recently_triggered: bool) -> str:
    """Statut d'une alerte face à une valeur (fonction pure)."""
    if alert.condition not in VALID_CONDITIONS:
        return STATUS_INVALID
    if current is None:
        return STATUS_NO_VALUE
    verdict = evaluate_condition(alert.condition, alert.threshold, current, previous)
    if verdict is None:
        return STATUS_NO_REFERENCE
    if not verdict:
        return STATUS_NOT_MET
    return STATUS_COOLDOWN if recently_triggered else STATUS_TRIGGERED


def run_check(alert_service, redis_client, notify: Optional[Callable] = None,
              cooldown_hours: int = COOLDOWN_HOURS, logger=None) -> dict:
    """Vérifie toutes les alertes actives. `notify(alert, value, previous, triggered_id) -> bool` envoie
    l'e-mail (True si envoyé) ; il n'est appelé que pour un déclenchement réel.

    Retourne un bilan : {checked, triggered, notified, statuses: {statut: n}, problems: [{id, name, status}]}.
    Le bilan est journalisé EN ENTIER (INFO) : « 0 déclenchée » doit toujours s'expliquer.
    """
    alerts = alert_service.get_active_alerts()
    recent = {t.alert_id for t in (alert_service.get_recent_triggered_alerts(hours=cooldown_hours) or [])}
    statuses: Counter = Counter()
    problems, triggered, notified = [], 0, 0
    for alert in alerts:
        try:
            current, previous = resolve_value(alert.indicator_id, redis_client)
            status = check_alert(alert, current, previous, alert.id in recent)
            statuses[status] += 1
            if status in (STATUS_NO_VALUE, STATUS_NO_REFERENCE, STATUS_INVALID):
                problems.append({'id': alert.id, 'name': alert.name, 'indicator': alert.indicator_id,
                                 'condition': alert.condition, 'status': status})
            if status == STATUS_TRIGGERED:
                triggered_id = alert_service.trigger_alert(alert, current, previous)
                if triggered_id:
                    triggered += 1
                    if notify:
                        try:
                            if notify(alert, current, previous, triggered_id):
                                alert_service.mark_notified(triggered_id)
                                notified += 1
                        except Exception as e:
                            if logger:
                                logger.error(f"[ALERTS] notification alerte {alert.id}: {e}")
                else:
                    statuses[STATUS_TRIGGERED] -= 1
                    statuses['error'] += 1
            alert_service.record_check(alert.id, current, status)
        except Exception as e:
            statuses['error'] += 1
            if logger:
                logger.error(f"[ALERTS] vérification alerte {getattr(alert, 'id', '?')}: {e}")
    summary = {'checked': len(alerts), 'triggered': triggered, 'notified': notified,
               'statuses': {k: v for k, v in statuses.items() if v}, 'problems': problems,
               'at': datetime.utcnow().isoformat()}
    if logger:
        logger.info(f"[ALERTS] Alertes économiques : {summary['checked']} vérifiées, {triggered} déclenchées, "
                    f"{notified} e-mails — bilan {summary['statuses']}")
        for p in problems:
            logger.warning(f"[ALERTS] alerte #{p['id']} « {p['name']} » ({p['indicator']} {p['condition']!r}) "
                           f"non évaluable : {p['status']}")
    return summary
