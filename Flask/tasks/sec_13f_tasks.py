"""SEC 13F ingestion task — parse TSV files and populate Redis indexes.

Data directory: /var/www/geopol/data/sec_13f/
Expected files: SUBMISSION.tsv, COVERPAGE.tsv, INFOTABLE.tsv

Redis keys produced:
  sec:13f:meta            -> {total_managers, total_cusips, quarter, ingested_at}
  sec:13f:mgr:{name}      -> {name, countries, aum, positions: [{cusip, issuer, value, shares}]}
  sec:13f:cusip:{cusip}    -> [{manager, value, shares}]  (top 30 holders)

Archive longue (Trade-Bot v2.2, 10 octobre 2026) : les clés Redis ne gardent que le dernier trimestre ; une orientation
institutionnelle (achats ou ventes d'un trimestre à l'autre) en demande au moins deux. Chaque ingestion inscrit donc, dans
`series_archive` (source `sec13f`), un agrégat par CUSIP pour le trimestre déclaré : valeur et nombre de titres détenus par
l'ensemble des gestionnaires, nombre de gestionnaires. Seuls les dépôts du trimestre dominant du jeu de données sont comptés :
un retardataire d'un trimestre antérieur ne doit pas réécrire l'agrégat de ce trimestre avec une partie des positions.
"""
import csv
import json
import logging
import os
import time
from collections import Counter, defaultdict
from datetime import datetime, timezone

from Flask.celery_app import celery_app

logger = logging.getLogger('geopol.sec_13f')

DATA_DIR = '/var/www/geopol/data/sec_13f'
ARCHIVE_SOURCE = 'sec13f'


def parse_period(text):
    """Date de fin de trimestre d'un dépôt (PERIODOFREPORT, « 30-JUN-2026 ») en UTC, ou None."""
    try:
        return datetime.strptime((text or '').strip().title(), '%d-%b-%Y').replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def dominant_period(periods):
    """Trimestre le plus représenté parmi les dépôts retenus (les retardataires d'autres trimestres sont écartés)."""
    counted = Counter(p for p in periods if p is not None)
    return counted.most_common(1)[0][0] if counted else None


def quarter_rows(period, totals):
    """Lignes d'archive du trimestre : {cusip: {issuer, value, shares, managers}} -> Row par CUSIP."""
    from Flask.modules.archive.store import Row
    return [Row(ARCHIVE_SOURCE, f'cusip:{cusip}', period, 'day',
                {'issuer': t['issuer'], 'value': t['value'], 'shares': t['shares'], 'managers': len(t['managers'])})
            for cusip, t in sorted(totals.items())]

# US state codes
US_STATES = {
    'AL', 'AK', 'AZ', 'AR', 'CA', 'CO', 'CT', 'DE', 'FL', 'GA',
    'HI', 'ID', 'IL', 'IN', 'IA', 'KS', 'KY', 'LA', 'ME', 'MD',
    'MA', 'MI', 'MN', 'MS', 'MO', 'MT', 'NE', 'NV', 'NH', 'NJ',
    'NM', 'NY', 'NC', 'ND', 'OH', 'OK', 'OR', 'PA', 'RI', 'SC',
    'SD', 'TN', 'TX', 'UT', 'VT', 'VA', 'WA', 'WV', 'WI', 'WY',
    'DC', 'PR', 'VI', 'GU', 'AS', 'MP',
}

# SEC EDGAR country codes -> ISO-2
SEC_COUNTRY_MAP = {
    'X0': 'GB', 'X1': 'GB', 'X2': 'GB', 'X3': 'GB',
    'A0': 'CA', 'A1': 'CA', 'A2': 'CA', 'A3': 'CA', 'A4': 'CA', 'A5': 'CA',
    'A6': 'JP', 'A8': 'AU',
    'C0': 'CN', 'C3': 'HK', 'C4': 'TW', 'C5': 'KR', 'C6': 'MO', 'C9': 'SG',
    'D0': 'BM', 'D5': 'KY', 'D8': 'VG',
    'E0': 'SA', 'E9': 'IL',
    'F3': 'EG', 'F4': 'ZA', 'F5': 'TW',
    'G4': 'RU', 'G7': 'SE',
    'H9': 'BR',
    'I0': 'FR',
    'J1': 'MX',
    'K3': 'HK', 'K5': 'IN', 'K6': 'ID', 'K7': 'MY', 'K8': 'PH',
    'L2': 'IE', 'L3': 'NL', 'L6': 'LU',
    'M0': 'DE', 'M5': 'AT',
    'N2': 'FI', 'N4': 'LU', 'N8': 'NO',
    'O1': 'PL', 'O4': 'PT', 'O5': 'MX', 'O9': 'ES',
    'P7': 'DK',
    'Q2': 'CZ', 'Q8': 'GR',
    'R5': 'HU', 'R9': 'IT',
    'T0': 'TH', 'T3': 'PH',
    'U0': 'CH', 'U3': 'LI',
    'V7': 'AE', 'V8': 'CH',
    'W1': 'CL',
    'Y7': 'BE', 'Y8': 'BG', 'Y9': 'CY',
    'Z2': 'LV', 'Z4': 'IS',
    '1E': 'EE', '1M': 'MT', '1Q': 'SI', '1U': 'SK', '1Z': 'HR',
    '2A': 'RO', '2B': 'LT', '2M': 'DE', '2N': 'GG',
}


def _resolve_country(code):
    code = (code or '').strip().upper()
    if not code:
        return 'US'
    if code in US_STATES:
        return 'US'
    if code in SEC_COUNTRY_MAP:
        return SEC_COUNTRY_MAP[code]
    if len(code) == 2 and code.isalpha():
        return code
    return 'US'


def _normalize_name(name):
    return (name or '').strip().upper().replace(',', '').replace('.', '').replace('/', ' ')


@celery_app.task(name='geopol.sec_13f_ingest', queue='data', time_limit=600, soft_time_limit=540)
def ingest_13f():
    """Parse 13F TSV files from disk and populate Redis indexes."""
    t0 = time.time()

    sub_path = os.path.join(DATA_DIR, 'SUBMISSION.tsv')
    cover_path = os.path.join(DATA_DIR, 'COVERPAGE.tsv')
    info_path = os.path.join(DATA_DIR, 'INFOTABLE.tsv')

    for p in [sub_path, cover_path, info_path]:
        if not os.path.exists(p):
            logger.warning("[13F] Missing file: %s", p)
            return {'error': f'Missing {p}'}

    # 1. SUBMISSION — filter 13F-HR
    hr_accessions = set()
    acc_period = {}
    with open(sub_path, 'r', encoding='utf-8') as f:
        for row in csv.DictReader(f, delimiter='\t'):
            if row.get('SUBMISSIONTYPE', '').strip() == '13F-HR':
                hr_accessions.add(row['ACCESSION_NUMBER'].strip())
                acc_period[row['ACCESSION_NUMBER'].strip()] = parse_period(row.get('PERIODOFREPORT'))
    logger.info("[13F] %d 13F-HR filings", len(hr_accessions))

    # 2. COVERPAGE — manager info
    cover_map = {}
    with open(cover_path, 'r', encoding='utf-8') as f:
        for row in csv.DictReader(f, delimiter='\t'):
            acc = row['ACCESSION_NUMBER'].strip()
            if (row.get('REPORTTYPE') or '').strip() != '13F HOLDINGS REPORT':
                continue
            cover_map[acc] = {
                'name': (row.get('FILINGMANAGER_NAME') or '').strip(),
                'country': _resolve_country(row.get('FILINGMANAGER_STATEORCOUNTRY', '')),
            }

    valid = hr_accessions & set(cover_map.keys())
    logger.info("[13F] %d valid accessions", len(valid))

    # Group by manager
    mgr_accs = defaultdict(list)
    for acc in valid:
        mgr_accs[_normalize_name(cover_map[acc]['name'])].append(acc)

    managers = {}
    for mgr_name, accs in mgr_accs.items():
        countries = sorted(set(cover_map[a]['country'] for a in accs))
        managers[mgr_name] = {
            'name': cover_map[accs[0]]['name'],
            'countries': countries,
        }

    # 3. INFOTABLE — positions
    acc_to_mgr = {}
    for mgr_name, accs in mgr_accs.items():
        for a in accs:
            acc_to_mgr[a] = mgr_name

    quarter = dominant_period(acc_period.get(a) for a in valid)
    quarter_totals = defaultdict(lambda: {'issuer': '', 'value': 0, 'shares': 0, 'managers': set()})
    mgr_positions = defaultdict(lambda: defaultdict(lambda: {'issuer': '', 'value': 0, 'shares': 0}))
    mgr_aum = defaultdict(int)
    lines = 0
    with open(info_path, 'r', encoding='utf-8') as f:
        for row in csv.DictReader(f, delimiter='\t'):
            lines += 1
            acc = row['ACCESSION_NUMBER'].strip()
            mgr = acc_to_mgr.get(acc)
            if not mgr:
                continue
            cusip = (row.get('CUSIP') or '').strip()
            if not cusip:
                continue
            try:
                value = int(row.get('VALUE', 0) or 0)
            except (ValueError, TypeError):
                value = 0
            try:
                shares = int(row.get('SSHPRNAMT', 0) or 0)
            except (ValueError, TypeError):
                shares = 0
            mgr_aum[mgr] += value
            if quarter is not None and acc_period.get(acc) == quarter:
                agg = quarter_totals[cusip]
                agg['issuer'] = agg['issuer'] or (row.get('NAMEOFISSUER') or '').strip()
                agg['value'] += value
                agg['shares'] += shares
                agg['managers'].add(mgr)
            mgr_positions[mgr][cusip]['issuer'] = (row.get('NAMEOFISSUER') or '').strip()
            mgr_positions[mgr][cusip]['value'] += value
            mgr_positions[mgr][cusip]['shares'] += shares
    logger.info("[13F] %d INFOTABLE lines processed", lines)

    # 4. Write to Redis
    try:
        from Flask.celery_app import get_redis
        rc = get_redis()
    except Exception:
        import redis
        rc = redis.Redis(host='localhost', port=6379, db=0)

    if not rc:
        return {'error': 'No Redis connection'}

    pipe = rc.pipeline()
    ttl = 90 * 86400  # 90 days

    # Build CUSIP inverse index
    cusip_holders = defaultdict(list)

    for mgr_name, info in managers.items():
        positions = mgr_positions.get(mgr_name, {})
        top50 = sorted(positions.items(), key=lambda x: x[1]['value'], reverse=True)[:50]
        mgr_data = {
            'name': info['name'],
            'countries': info['countries'],
            'aum': mgr_aum.get(mgr_name, 0),
            'positions': [
                {'cusip': c, 'issuer': d['issuer'], 'value': d['value'], 'shares': d['shares']}
                for c, d in top50
            ],
        }
        key = f'sec:13f:mgr:{mgr_name}'
        pipe.setex(key, ttl, json.dumps(mgr_data))

        for c, d in top50:
            cusip_holders[c].append({
                'manager': mgr_name,
                'countries': info['countries'],
                'value': d['value'],
            })

    # Write CUSIP index (top 30 holders per CUSIP)
    for cusip, holders in cusip_holders.items():
        holders.sort(key=lambda x: x['value'], reverse=True)
        top30 = holders[:30]
        pipe.setex(f'sec:13f:cusip:{cusip}', ttl, json.dumps(top30))

    # Archive longue : agrégats par CUSIP du trimestre déclaré
    archived = None
    if quarter is not None and quarter_totals:
        try:
            from Flask.modules.archive.store import PgArchiveStore
            archived = PgArchiveStore().upsert_many(quarter_rows(quarter, quarter_totals))
            logger.info("[13F] Archive %s : %s", quarter.date().isoformat(), archived)
        except Exception as e:
            logger.warning("[13F] Archive du trimestre impossible : %s", e)

    # Meta
    meta = {
        'quarter': quarter.date().isoformat() if quarter else None,
        'archived': archived,
        'total_managers': len(managers),
        'total_cusips': len(cusip_holders),
        'lines_processed': lines,
        'ingested_at': time.strftime('%Y-%m-%d %H:%M:%S'),
        'elapsed_sec': round(time.time() - t0, 1),
    }
    pipe.setex('sec:13f:meta', ttl, json.dumps(meta))

    pipe.execute()
    logger.info("[13F] Ingestion complete: %d managers, %d CUSIPs in %.1fs",
                len(managers), len(cusip_holders), time.time() - t0)
    return meta
