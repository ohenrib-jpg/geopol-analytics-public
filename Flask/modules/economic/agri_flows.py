"""
Flux d'engrais par bloc (canal d'intrants d'OMEGA, PR B ; décisions de l'auteur du 24/10/2026).

Un pays sanctionné ne perd pas ses ventes d'engrais, il les redirige : le choc frappe les importateurs qui appliquent
les sanctions, et la comparaison des trois blocs (UE et partenaires, États-Unis et partenaires, BRICS) donne le sens
des flux. Ce module mesure, pour chaque importateur et chaque bloc, la part de la Russie et de la Biélorussie dans
les importations d'engrais azotés (SH 3102), potassiques (3104) et composés (3105), en 2021 (avant la guerre) et
les deux dernières années, d'après les déclarations des importateurs à COMTRADE (la Russie et la Biélorussie ne
déclarent plus depuis 2022).

Les plateformes de réexportation (Belgique, Pays-Bas) brouillent l'origine : un engrais russe acheté par la France à
un négociant belge est déclaré « Belgique ». La part russe et biélorusse est donc un intervalle :

- borne basse : les seules importations directes ;
- borne haute : plus, pour chaque plateforme, le plus petit de ses ventes au pays et de ses propres importations
  russes et biélorusses de l'année (tout ce qu'elle a pu revendre) ; plateforme non lue : ses ventes entières ;
- estimation : plus les ventes de la plateforme au prorata de sa propre part russe et biélorusse (hypothèse
  proportionnelle), absente si la part de la plateforme n'est pas lue.

Chaque bloc a un noyau et un cercle (décisions de l'auteur du 25/10/2026). Les noyaux ne se recoupent pas : l'UE des
27, les États-Unis, les membres des BRICS (l'alliance stratégique l'emporte sur l'accord commercial : le Brésil,
l'Égypte et l'Afrique du Sud sont au noyau des BRICS). Les cercles peuvent se recouper, et chaque recoupement est
signalé : le cercle de l'UE est la liste officielle de ses partenaires d'accords commerciaux en vigueur (84 pays, page
de la Commission, eu_trade_partners.json) ; celui des États-Unis, leurs 20 partenaires d'accords de libre-échange
(USTR), le Japon et l'UE des 27. La composition actuelle vaut pour toutes les années (comparaison sur les mêmes pays).

Le noyau européen se lit d'un bloc : COMTRADE publie l'UE des 27 comme déclarant (importations hors UE, par pays
d'origine), sans double comptage du commerce entre membres. Les membres restent lus un par un, avec leur prise : part
du membre dans les importations russes et biélorusses de l'Union rapportée à sa part dans ses importations hors UE
(au-delà de 1, il prend plus que son poids).

Rien n'est inventé : une année non déclarée reste absente (et sort de la comparaison), un bloc dont l'appel échoue le
dit et garde au plus sa lecture précédente, datée ; un lot de pays en échec est nommé, le bloc est alors partiel. Un
partenaire absent de la ventilation d'une année déclarée est un zéro mesuré (le pays n'a rien déclaré de ce
fournisseur).
"""

import json
import logging
import pathlib
from datetime import datetime

logger = logging.getLogger(__name__)

REDIS_KEY = 'economic:agri_inputs:bloc_flows'
REDIS_TTL = 21 * 86400            # tâche hebdomadaire ; données annuelles

HS_CODES = {'3102': 'nitrogen', '3104': 'potash', '3105': 'compound'}
WORLD = '0'
RUSSIA, BELARUS, CHINA = '643', '112', '156'
HUBS = {'56': 'BE', '528': 'NL'}          # plateformes de réexportation de l'UE
BASE_YEAR = 2021                           # dernière année avant la guerre et les sanctions

EU27 = 'EU27'                              # déclarant COMTRADE 97 : l'Union, importations hors UE
EU27_MEMBERS = ('AT', 'BE', 'BG', 'HR', 'CY', 'CZ', 'DK', 'EE', 'FI', 'FR', 'DE', 'GR', 'HU', 'IE', 'IT', 'LV', 'LT',
                'LU', 'MT', 'NL', 'PL', 'PT', 'RO', 'SK', 'SI', 'ES', 'SE')
EU_PARTNERS_FILE = pathlib.Path(__file__).with_name('eu_trade_partners.json')
# Accords de libre-échange des États-Unis en vigueur (USTR, « Free Trade Agreements ») : 20 pays
US_FTA_PARTNERS = ('AU', 'BH', 'CA', 'CL', 'CO', 'CR', 'DO', 'SV', 'GT', 'HN', 'IL', 'JO', 'KR', 'MX', 'MA', 'NI', 'OM',
                   'PA', 'PE', 'SG')
BRICS_MEMBERS = ('BR', 'CN', 'IN', 'ZA', 'EG', 'ET', 'IR', 'AE', 'ID')   # la Russie, fournisseur, ne déclare plus
CHUNK = 20                                 # déclarants par appel : la réponse reste loin du plafond de lignes


def eu_partners():
    """Partenaires d'accords commerciaux en vigueur de l'UE (liste officielle relevée, avec accord et statut)."""
    return json.loads(EU_PARTNERS_FILE.read_text(encoding='utf-8'))


def blocs():
    """Composition des trois blocs : noyau (disjoint), cercle (recoupements signalés), total du noyau."""
    return {
        'eu': {'label': 'UE et partenaires', 'core': EU27_MEMBERS, 'core_total': EU27,
               'circle': tuple(p['iso2'] for p in eu_partners()['partners'])},
        'us': {'label': 'États-Unis et partenaires', 'core': ('US',), 'core_total': None,
               'circle': US_FTA_PARTNERS + ('JP', EU27)},
        'brics': {'label': 'BRICS', 'core': BRICS_MEMBERS, 'core_total': None, 'circle': ()},
    }


HUB_BLOC = 'eu'                            # les plateformes sont lues avec le bloc européen, en premier

# Lecture mensuelle (décision de l'auteur du 25/10/2026 : la moyenne annuelle écrase les retournements) : les noyaux et
# les grands importateurs de l'UE, sur les 24 derniers mois, part directe (borne basse : les plateformes ne sont pas
# démêlées au mois) sur 3 mois glissants, comparée aux mêmes mois un an plus tôt.
MONTHLY_REPORTERS = (EU27, 'US') + BRICS_MEMBERS + ('FR', 'DE', 'IT', 'ES', 'PL', 'NL', 'BE')
MONTHS_BACK = 24
MONTHS_PER_CALL = 12
MONTHLY_CHUNK = 9


def flow_years(now):
    """2021, puis les deux dernières années (l'année en cours n'est pas encore déclarée)."""
    return [BASE_YEAR, now.year - 2, now.year - 1]


def _value(cell, partner):
    """Importations déclarées depuis `partner` ; absent de la ventilation d'une année déclarée : zéro mesuré."""
    row = cell.get(partner)
    return row['value_usd'] if row else 0.0


def _share(part, total):
    return round(part / total, 4) if total else None


def hub_reading(cell):
    """Importations russes et biélorusses d'une plateforme pour un produit et une année, ou None si non déclarées."""
    world = (cell or {}).get(WORLD)
    if not world or world['value_usd'] <= 0:
        return None
    return {'rb_usd': _value(cell, RUSSIA) + _value(cell, BELARUS), 'total_usd': world['value_usd']}


def importer_reading(cell, reporter_code, hubs, outside=None):
    """Lecture d'un importateur pour un produit et une année.

    cell : {partenaire: {'value_usd', 'net_wgt_kg', 'wgt_estimated'}} (ventilation COMTRADE, ligne « Monde » = '0').
    hubs : {code plateforme: hub_reading ou None} pour le même produit et la même année.
    outside : codes de partenaires à retirer du total pour le total « hors bloc » (membres de l'UE), facultatif.
    None si l'année n'est pas déclarée (pas de ligne « Monde »).
    """
    world = (cell or {}).get(WORLD)
    if not world or world['value_usd'] <= 0:
        return None
    total = world['value_usd']
    ru, by, cn = _value(cell, RUSSIA), _value(cell, BELARUS), _value(cell, CHINA)
    direct = ru + by
    cap_sum, prop_sum, prop_known, via = 0.0, 0.0, True, {}
    for code, name in HUBS.items():
        if code == reporter_code:
            continue
        bought = _value(cell, code)
        if bought <= 0:
            continue
        hub = hubs.get(code)
        if hub:
            cap = min(bought, hub['rb_usd'])
            hub_share = hub['rb_usd'] / hub['total_usd']
            prop_sum += bought * hub_share
        else:                                  # plateforme non lue : tout ce qu'elle vend a pu être russe
            cap, hub_share, prop_known = bought, None, False
        cap_sum += cap
        via[name] = {'imports_usd': round(bought), 'hub_share_rb': None if hub_share is None else round(hub_share, 4),
                     'cap_usd': round(cap)}
    weight = world.get('net_wgt_kg')
    return {
        'total_usd': round(total),
        'weight_t': round(weight / 1000) if weight else None,
        'weight_estimated': bool(world.get('wgt_estimated')) if weight else None,
        'share_ru': _share(ru, total), 'share_by': _share(by, total), 'share_cn': _share(cn, total),
        'share_rb': {'low': _share(direct, total), 'high': min(1.0, _share(direct + cap_sum, total)),
                     'estimate': _share(direct + prop_sum, total) if prop_known else None},
        'rb_usd': {'low': round(direct), 'high': round(min(total, direct + cap_sum))},
        'via_hubs': via,
        **({'extra_total_usd': round(total - sum(_value(cell, p) for p in outside if p != reporter_code))}
           if outside else {}),
    }


def _aggregate(readings):
    """Somme d'un ensemble de lectures (même produit, même année) : parts du bloc, intervalle, volume."""
    total = sum(r['total_usd'] for r in readings.values())
    low = sum(r['rb_usd']['low'] for r in readings.values())
    high = sum(r['rb_usd']['high'] for r in readings.values())
    cn = sum(r['share_cn'] * r['total_usd'] for r in readings.values())
    weights = [r['weight_t'] for r in readings.values()]
    return {
        'reporters': sorted(readings),
        'total_usd': round(total),
        'share_rb': {'low': _share(low, total), 'high': _share(high, total)},
        'share_cn': _share(cn, total),
        # volume publié seulement si chaque pays déclare un poids ; poids estimés par COMTRADE signalés
        'weight_t': sum(weights) if weights and all(w is not None for w in weights) else None,
        'weight_estimated': any(r['weight_estimated'] for r in readings.values()) or None,
    }


def bloc_reading(values, reporters, years, hubs_by_year, outside=None):
    """Lectures d'un ensemble de pays à partir des réponses de ComtradeConnector.get_partner_series.

    values : {code déclarant: {sh: {année: ventilation}}} ; reporters : {iso2: code} ;
    hubs_by_year : {(sh, année): {code plateforme: hub_reading ou None}} ; outside : voir importer_reading.
    """
    importers, aggregate, change = {}, {}, {}
    for hs in HS_CODES:
        per_year = {}
        for year in years:
            readings = {}
            for iso, code in reporters.items():
                cell = (((values.get(code) or {}).get(hs) or {}).get(str(year)))
                r = importer_reading(cell, code, hubs_by_year.get((hs, year)) or {}, outside)
                if r is not None:
                    readings[iso] = r
                    importers.setdefault(iso, {}).setdefault(hs, {})[str(year)] = r
            per_year[year] = readings
            agg = _aggregate(readings) if readings else None
            if agg is not None:
                agg['missing'] = sorted(set(reporters) - set(readings))
            aggregate.setdefault(hs, {})[str(year)] = agg
        change[hs] = _change(per_year, years)
    return {'importers': importers, 'aggregate': aggregate, 'change': change}


def _change(per_year, years):
    """Évolution depuis 2021 sur un panel constant : les pays déclarés en 2021 et la dernière année où il y en a."""
    base = per_year.get(BASE_YEAR) or {}
    for year in sorted((y for y in years if y != BASE_YEAR), reverse=True):
        panel = sorted(set(base) & set(per_year.get(year) or {}))
        if panel:
            before = _aggregate({k: base[k] for k in panel})
            after = _aggregate({k: per_year[year][k] for k in panel})
            return {
                'from': BASE_YEAR, 'to': year, 'panel': panel,
                'share_rb_from': before['share_rb'], 'share_rb_to': after['share_rb'],
                'share_cn_from': before['share_cn'], 'share_cn_to': after['share_cn'],
                'value_ratio': round(after['total_usd'] / before['total_usd'], 3) if before['total_usd'] else None,
            }
    return None


def take_ratios(importers, years):
    """Prise de chaque membre : sa part des importations russes et biélorusses directes des membres, rapportée à sa
    part de leurs importations hors bloc. Au-delà de 1, le membre prend plus que son poids ; None si non déclaré."""
    out = {}
    for hs in HS_CODES:
        for year in years:
            rows = {iso: r[hs][str(year)] for iso, r in importers.items()
                    if str(year) in (r.get(hs) or {}) and r[hs][str(year)].get('extra_total_usd')}
            rb = sum(r['rb_usd']['low'] for r in rows.values())
            extra = sum(r['extra_total_usd'] for r in rows.values())
            if not rb or not extra:
                continue
            for iso, r in rows.items():
                out.setdefault(iso, {}).setdefault(hs, {})[str(year)] = round(
                    (r['rb_usd']['low'] / rb) / (r['extra_total_usd'] / extra), 3)
    return out


def hubs_from(values, years):
    """Lectures des plateformes, tirées de la réponse du bloc qui les déclare."""
    out = {}
    for hs in HS_CODES:
        for year in years:
            out[(hs, year)] = {code: hub_reading(((values.get(code) or {}).get(hs) or {}).get(str(year)))
                               for code in HUBS}
    return out


def fetch_values(connector, isos, years):
    """Ventilations de plusieurs déclarants, par lots de CHUNK. Rend (valeurs fusionnées, {iso: raison} des pays dont
    l'appel a échoué, informations de source). Les pays absents de la table officielle de COMTRADE ne sont pas
    demandés (voir build_flows, qui les nomme)."""
    values, failed, records, cached = {}, {}, 0, True
    known = [i for i in isos if connector.reporter_code(i)]
    for start in range(0, len(known), CHUNK):
        part = known[start:start + CHUNK]
        resp = connector.get_partner_series(part, list(HS_CODES), years, 'M')
        if not (isinstance(resp, dict) and resp.get('success')):
            for iso in part:
                failed[iso] = (resp or {}).get('error') or 'réponse COMTRADE vide'
            continue
        values.update(resp.get('values') or {})
        records += resp.get('records') or 0
        cached = cached and bool(resp.get('cached'))
    return values, failed, {'api': 'UN Comtrade', 'records': records, 'cached': cached}


def month_shift(ym, k):
    """'AAAAMM' décalé de k mois."""
    y, m = divmod(int(ym[:4]) * 12 + int(ym[4:]) - 1 + k, 12)
    return f'{y:04d}{m + 1:02d}'


def month_window(now):
    """Les MONTHS_BACK mois qui précèdent le mois en cours (jamais déclaré), du plus ancien au plus récent."""
    last = month_shift(f'{now.year:04d}{now.month:02d}', -1)
    return [month_shift(last, -k) for k in range(MONTHS_BACK - 1, -1, -1)]


def _months_sum(cells, months):
    """(importations russes et biélorusses directes, total) sur des mois tous déclarés, sinon None."""
    rb = total = 0.0
    for ym in months:
        world = (cells.get(ym) or {}).get(WORLD)
        if not world or world['value_usd'] <= 0:
            return None
        rb += _value(cells[ym], RUSSIA) + _value(cells[ym], BELARUS)
        total += world['value_usd']
    return rb, total


ESTIMATE_HISTORY = 12             # mois déclarés qui précèdent le mois manquant : bornes de l'estimation
ESTIMATE_MIN_HISTORY = 6          # en dessous, aucune estimation


def _declared(cells, ym):
    world = (cells.get(ym) or {}).get(WORLD)
    return bool(world and world['value_usd'] > 0)


def estimated_window(cells, window):
    """Part estimée d'une fenêtre de 3 mois dont UN mois n'est pas déclaré (décision de l'auteur du 25/10/2026).

    La part mesurée reste absente ; l'estimation est un intervalle, publié à part et marqué estimé. Le mois manquant
    doit avoir ses deux voisins déclarés. Bornes : sa part russe et biélorusse et son volume entre le minimum et le
    maximum de ses ESTIMATE_HISTORY derniers mois déclarés (les cargaisons font qu'un mois peut tripler ses voisins :
    juin 2026 à 14,2 % dans l'UE entre 4,0 et 5,4 %) ; estimation centrale : moyenne des deux voisins. None si
    l'estimation n'est pas possible (deux mois manquants, voisin absent, moins de ESTIMATE_MIN_HISTORY mois d'histoire).
    """
    missing = [ym for ym in window if not _declared(cells, ym)]
    if len(missing) != 1:
        return None
    m = missing[0]
    before, after = month_shift(m, -1), month_shift(m, 1)
    if not (_declared(cells, before) and _declared(cells, after)):
        return None
    history = [ym for ym in (month_shift(m, -k) for k in range(1, ESTIMATE_HISTORY + 1)) if _declared(cells, ym)]
    if len(history) < ESTIMATE_MIN_HISTORY:
        return None

    def month(ym):
        world = cells[ym][WORLD]['value_usd']
        return (_value(cells[ym], RUSSIA) + _value(cells[ym], BELARUS)) / world, world

    shares, totals = zip(*(month(ym) for ym in history))
    known = [month(ym) for ym in window if ym != m]
    rb_known = sum(sh * t for sh, t in known)
    t_known = sum(t for _, t in known)
    corners = [(rb_known + sh * t) / (t_known + t)
               for sh in (min(shares), max(shares)) for t in (min(totals), max(totals))]
    (s1, t1), (s2, t2) = month(before), month(after)
    sh_mid, t_mid = (s1 + s2) / 2, (t1 + t2) / 2
    return {
        'low': round(min(corners), 4), 'high': round(max(corners), 4),
        'estimate': round((rb_known + sh_mid * t_mid) / (t_known + t_mid), 4),
        'interpolated': f'{m[:4]}-{m[4:]}', 'history_months': len(history),
        'class': 'estimée',
        'method': ('mois non déclaré : part et volume bornés par les 12 derniers mois déclarés, '
                   'estimation centrale = moyenne des deux mois voisins'),
        'note': ("estimation, pas une mesure : les engrais arrivent par cargaisons et un mois peut tripler ses "
                 "voisins ; seul l'intervalle a un sens, l'estimation centrale peut s'en écarter fortement"),
    }


def monthly_reading(cells, now=None):
    """Lecture mensuelle d'un importateur pour un produit : cells = {'AAAAMM': ventilation}. Dernier mois déclaré, part
    directe sur les 3 mois qui s'y terminent (tous déclarés, sinon absente), mêmes mois un an plus tôt, écart en points,
    et la série mois par mois. Un mois non déclaré est nommé (missing_months) ; s'il est seul et encadré, une part
    estimée est publiée à côté, en intervalle (estimated_window), jamais à la place de la mesure. None si aucun mois
    n'est déclaré."""
    declared = sorted(ym for ym, c in (cells or {}).items()
                      if (c.get(WORLD) or {}).get('value_usd', 0) > 0)
    if not declared:
        return None
    latest = declared[-1]
    window = [month_shift(latest, -2), month_shift(latest, -1), latest]
    now_sum = _months_sum(cells, window)
    prev_sum = _months_sum(cells, [month_shift(ym, -12) for ym in window])
    share = _share(*now_sum) if now_sum else None
    prev = _share(*prev_sum) if prev_sum else None
    out = {
        'latest': f'{latest[:4]}-{latest[4:]}',
        'share_rb_3m': share, 'share_rb_3m_prev_year': prev,
        'delta_pts': round((share - prev) * 100, 1) if share is not None and prev is not None else None,
        'total_usd_3m': round(now_sum[1]) if now_sum else None,
        'months': {f'{ym[:4]}-{ym[4:]}': _share(_value(cells[ym], RUSSIA) + _value(cells[ym], BELARUS),
                                                cells[ym][WORLD]['value_usd']) for ym in declared[-12:]},
    }
    if now is not None:
        out['lag_months'] = (now.year * 12 + now.month) - (int(latest[:4]) * 12 + int(latest[4:]))
    prev_window = [month_shift(ym, -12) for ym in window]
    missing = [f'{ym[:4]}-{ym[4:]}' for ym in prev_window + window if not _declared(cells, ym)]
    if missing:
        out['missing_months'] = missing
        est_now = None if now_sum else estimated_window(cells, window)
        est_prev = None if prev_sum else estimated_window(cells, prev_window)
        if est_now:
            out['share_rb_3m_estimated'] = est_now
        if est_prev:
            out['share_rb_3m_prev_year_estimated'] = est_prev
        a = est_now or ({'low': share, 'high': share, 'estimate': share} if share is not None else None)
        b = est_prev or ({'low': prev, 'high': prev, 'estimate': prev} if prev is not None else None)
        if a and b and (est_now or est_prev):
            out['delta_pts_estimated'] = {'low': round((a['low'] - b['high']) * 100, 1),
                                          'high': round((a['high'] - b['low']) * 100, 1),
                                          'estimate': round((a['estimate'] - b['estimate']) * 100, 1)}
    return out


def monthly_bloc(cells_by_iso, members):
    """Agrégat mensuel d'un noyau de plusieurs pays. La fenêtre de 3 mois se termine au dernier mois médian des
    membres (le plus en retard ne fixe plus la fenêtre : la Chine ne déclare ses mois que jusqu'à décembre 2024) ; le
    panel est l'ensemble des membres qui déclarent ces mois et les mêmes un an plus tôt. Les membres en retard sont
    nommés avec leur dernier mois (stale), les autres absents dans missing."""
    latest = {}
    for iso in members:
        cells = cells_by_iso.get(iso) or {}
        declared = [ym for ym, c in cells.items() if (c.get(WORLD) or {}).get('value_usd', 0) > 0]
        if declared:
            latest[iso] = max(declared)
    if not latest:
        return None
    end = sorted(latest.values())[len(latest) // 2]
    window = [month_shift(end, -2), month_shift(end, -1), end]
    rb = total = rb_prev = total_prev = 0.0
    panel = []
    for iso in members:
        cells = cells_by_iso.get(iso) or {}
        now_sum = _months_sum(cells, window)
        prev_sum = _months_sum(cells, [month_shift(ym, -12) for ym in window])
        if now_sum and prev_sum:
            panel.append(iso)
            rb, total = rb + now_sum[0], total + now_sum[1]
            rb_prev, total_prev = rb_prev + prev_sum[0], total_prev + prev_sum[1]
    if not panel:
        return None
    share, prev = _share(rb, total), _share(rb_prev, total_prev)
    stale = {iso: f'{ym[:4]}-{ym[4:]}' for iso, ym in latest.items() if ym < end}
    return {'latest': f'{end[:4]}-{end[4:]}', 'panel': panel, 'stale': stale,
            'missing': sorted(set(members) - set(panel) - set(stale)),
            'share_rb_3m': share, 'share_rb_3m_prev_year': prev, 'delta_pts': round((share - prev) * 100, 1)}


def build_monthly(connector, now, previous=None):
    """Lecture mensuelle des noyaux et des grands importateurs européens. Un appel en échec nomme ses pays ; si rien
    n'est lu, la lecture précédente est gardée, marquée reportée."""
    months = month_window(now)
    isos = [i for i in MONTHLY_REPORTERS if connector.reporter_code(i)]
    cells, failed, records = {}, {}, 0
    for start in range(0, len(isos), MONTHLY_CHUNK):
        part = isos[start:start + MONTHLY_CHUNK]
        for m0 in range(0, len(months), MONTHS_PER_CALL):
            batch = months[m0:m0 + MONTHS_PER_CALL]
            resp = connector.get_partner_series(part, list(HS_CODES), [int(m) for m in batch], 'M', freq='M')
            if not (isinstance(resp, dict) and resp.get('success')):
                for iso in part:
                    failed.setdefault(iso, (resp or {}).get('error') or 'réponse COMTRADE vide')
                continue
            records += resp.get('records') or 0
            for iso in part:
                for hs, by_month in ((resp.get('values') or {}).get(connector.reporter_code(iso)) or {}).items():
                    cells.setdefault(iso, {}).setdefault(hs, {}).update(by_month)
    out = {'window': [f'{months[0][:4]}-{months[0][4:]}', f'{months[-1][:4]}-{months[-1][4:]}'], 'failed': failed,
           'source': {'api': 'UN Comtrade', 'freq': 'M', 'records': records}}
    readings = {iso: {hs: r for hs in HS_CODES if (r := monthly_reading((cells.get(iso) or {}).get(hs), now))}
                for iso in isos if iso not in failed}
    readings = {iso: r for iso, r in readings.items() if r}
    if not readings:
        out.update(status='echec', error=next(iter(failed.values()), 'aucun mois déclaré'))
        prev = (previous or {}).get('monthly') or {}
        if prev.get('importers'):
            out.update(importers=prev['importers'], blocs=prev.get('blocs'),
                       carried_from=prev.get('carried_from') or (previous or {}).get('computed_at'))
        return out
    blocs_m = {
        'eu': {hs: (readings.get(EU27) or {}).get(hs) for hs in HS_CODES},
        'us': {hs: (readings.get('US') or {}).get(hs) for hs in HS_CODES},
        'brics': {hs: monthly_bloc({i: (cells.get(i) or {}).get(hs) for i in BRICS_MEMBERS}, BRICS_MEMBERS)
                  for hs in HS_CODES},
    }
    out.update(status='partiel' if failed else 'ok', importers=readings, blocs=blocs_m)
    return out


def build_flows(connector, now=None, previous=None):
    """Noyau puis cercle de chaque bloc, plateformes d'abord (bloc européen). Un bloc dont aucun pays n'est lu le dit
    (status 'echec', raison) et garde au plus sa lecture précédente, marquée reportée ; un bloc lu en partie est
    'partiel' et nomme les pays manquants."""
    now = now or datetime.utcnow()
    years = flow_years(now)
    composition = blocs()
    previous_blocs = (previous or {}).get('blocs') or {}
    core_of = {iso: name for name, b in composition.items() for iso in b['core'] + ((b['core_total'],)
                                                                                    if b['core_total'] else ())}
    out = {'computed_at': now.isoformat(timespec='seconds') + 'Z', 'years': years, 'hs': HS_CODES,
           'suppliers': {'RU': RUSSIA, 'BY': BELARUS}, 'hubs': sorted(HUBS.values()),
           'eu_partners_source': {k: v for k, v in eu_partners().items() if k != 'partners'}, 'blocs': {}}
    hubs_by_year, all_values, all_failed, read = {}, {}, {}, set()
    for name in [HUB_BLOC] + [b for b in composition if b != HUB_BLOC]:
        bloc = composition[name]
        core_isos = list(bloc['core']) + ([bloc['core_total']] if bloc['core_total'] else [])
        circle_isos = list(bloc['circle'])
        wanted = core_isos + [i for i in circle_isos if i not in core_isos]
        # un pays déjà lu pour un bloc précédent (Canada, Japon, UE des 27…) ne coûte pas un second appel
        new_values, new_failed, source = fetch_values(connector, [i for i in wanted if i not in read], years)
        all_values.update(new_values)
        all_failed.update(new_failed)
        read.update(wanted)
        failed = {i: all_failed[i] for i in wanted if i in all_failed}
        values = {c: all_values[c] for c in (connector.reporter_code(i) for i in wanted if i not in failed)
                  if c in all_values}
        entry = {'label': bloc['label'],
                 'not_reporting': sorted(i for i in wanted if not connector.reporter_code(i))}
        if not values:
            entry.update(status='echec', error=next(iter(failed.values()), 'aucun pays lu'), failed=failed)
            prev = previous_blocs.get(name)
            if prev and (prev.get('status') in ('ok', 'partiel') or prev.get('carried_from')):
                entry.update({k: prev[k] for k in ('core', 'circle', 'source') if k in prev})
                entry['carried_from'] = prev.get('carried_from') or (previous or {}).get('computed_at')
            logger.warning('[AGRI_FLOWS] bloc %s en échec : %s', name, entry['error'])
            out['blocs'][name] = entry
            continue
        if name == HUB_BLOC:
            hubs_by_year = hubs_from(values, years)
        codes = {iso: connector.reporter_code(iso) for iso in core_isos + circle_isos
                 if iso not in failed and connector.reporter_code(iso)}
        members = {iso: codes[iso] for iso in bloc['core'] if iso in codes}
        outside = [connector.reporter_code(i) for i in EU27_MEMBERS] if name == 'eu' else None
        core = bloc_reading(values, members, years, hubs_by_year, outside)
        if bloc['core_total'] and bloc['core_total'] in codes:
            total = bloc_reading(values, {bloc['core_total']: codes[bloc['core_total']]}, years, {})
            core['aggregate_members'], core['change_members'] = core['aggregate'], core['change']
            core['aggregate'] = {hs: {y: (a and dict(a, total_of=bloc['core_total'])) for y, a in by_year.items()}
                                 for hs, by_year in total['aggregate'].items()}
            core['change'] = total['change']
            core['importers'][bloc['core_total']] = total['importers'].get(bloc['core_total'], {})
        if outside:
            core['take_ratio'] = take_ratios({i: r for i, r in core['importers'].items() if i in members}, years)
        circle_members = {iso: codes[iso] for iso in circle_isos if iso in codes}
        circle = bloc_reading(values, circle_members, years, hubs_by_year)
        shared = {iso: core_of[iso] for iso in circle_isos if core_of.get(iso) and core_of[iso] != name}
        own = bloc_reading(values, {i: c for i, c in circle_members.items() if i not in shared}, years, hubs_by_year)
        circle.update(shared=shared, aggregate_own=own['aggregate'], change_own=own['change'])
        entry.update(status='partiel' if failed else 'ok', failed=failed, core=core, circle=circle, source=dict(
            source, fetched_at=now.isoformat(timespec='seconds') + 'Z', hubs_read=bool(hubs_by_year)))
        out['blocs'][name] = entry
    out['monthly'] = build_monthly(connector, now, previous)
    return out
