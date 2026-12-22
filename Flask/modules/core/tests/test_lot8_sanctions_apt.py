"""Lot 8 de l'audit fonctionnel (20/12/2026) : OpenSanctions et menaces APT en données réelles.

Défauts : sans clé d'API, OpenSanctions rendait une liste de pays écrite dans le code et des totaux à 0 présentés comme
un succès ; l'agrégation donnait « Élevée » à toute entrée sans sévérité ; la tâche APT publiait huit groupes écrits dans
le code, sévérité et nombre de techniques inventés, ce nombre affiché comme « IOCs ».

Doublures : session HTTP, Redis, base. Le format des données reproduit les réponses réelles relevées le 20/12/2026 (deux
lignes réelles de `targets.simple.csv` d'OpenSanctions ; structure STIX d'Enterprise ATT&CK 20.1). Elles prouvent la
logique, pas les valeurs du serveur. Contrôle sur le serveur : commande L8 (`sec:opensanctions:snapshot`,
`sec:attack:groups`, `sec:threats:apt`).
"""

from datetime import datetime, timedelta

import pytest

# ── OpenSanctions ────────────────────────────────────────────────────────────────────────────────────────────────

CSV_HEADER = ('"id","schema","name","aliases","birth_date","countries","addresses","identifiers","sanctions","phones",'
              '"emails","program_ids","dataset","first_seen","last_seen","last_change"')
CSV_ROWS = [   # lignes réelles du 20/12/2026 (champ « sanctions » abrégé)
    '"NK-223BSVnvKHYB96adihNXXZ","Vessel","Abrau","ABRAU","","","","IMO9422964","2026-07-24;Article 3s(2)","","",'
    '"EU-MARE;EU-RUS;SECO-UKRAINE","EU Council Official Journal Sanctioned Entities;EU Sanctions Map;Switzerland SECO '
    'Sanctions/Embargoes","2026-07-30T08:48:01","2026-12-20T12:25:04","2026-11-16T09:16:08"',
    '"NK-223CQDBzp8MRkdJMDiqXn3","Organization","Myanmar Yatai International Holding Group Co., LTD.","Shwe Kokko '
    'Special Economic Zone;Yatai New City","","mm","Hpa-An City","103919088","GLOMAG - Executive Order 13818","","",'
    '"US-GLOMAG","US OFAC Specially Designated Nationals (SDN) List;US Trade Consolidated Screening List (CSL)",'
    '"2025-09-08T14:10:01","2026-12-20T12:53:05","2026-01-26T16:10:01"',
    '"NK-test-ru","Person","Ivan Exemple","","","ru;ua","","","","","","EU-RUS","EU Sanctions Map",'
    '"2026-12-19T17:53:05","2026-12-20T12:53:05","2026-12-19T17:53:05"',
]
STATS = {'last_change': '2026-12-20T04:52:06', 'target_count': 74846,
         'targets': {'countries': [{'code': 'ru', 'count': 23789, 'label': 'Russia'},
                                   {'code': 'mm', 'count': 410, 'label': 'Myanmar'}],
                     'schemata': [{'name': 'Person', 'count': 41467}]},
         'sanctions': {'programs': [{'id': 'EU-RUS', 'count': 2500}]}}
INDEX = {'version': '20261220134704-fpd', 'updated_at': '2026-12-20T13:47:04',
         'statistics_url': 'https://data.opensanctions.org/x/statistics.json',
         'resources': [{'name': 'targets.simple.csv', 'url': 'https://data.opensanctions.org/x/targets.simple.csv'}]}


class _Resp:
    def __init__(self, payload=None, lines=None, status=200):
        self.payload, self.lines, self.status_code = payload, lines, status

    def json(self):
        return self.payload

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f'HTTP {self.status_code}')

    def iter_lines(self):
        return iter(line.encode() for line in self.lines)


class _OSSession:
    def __init__(self, fail=False):
        self.fail = fail

    def get(self, url, **kw):
        if self.fail:
            raise ConnectionError('pas de réseau')
        if url.endswith('index.json'):
            return _Resp(INDEX)
        if url.endswith('statistics.json'):
            return _Resp(STATS)
        return _Resp(lines=[CSV_HEADER] + CSV_ROWS)


def _snapshot():
    from Flask.security_governance import opensanctions_public as osp
    return osp.build_snapshot(session=_OSSession())


def test_the_public_snapshot_keeps_real_targets_most_recent_first():
    snap = _snapshot()
    assert snap['success'] and snap['version'] == '20261220134704-fpd' and snap['target_count'] == 74846
    assert [t['name'] for t in snap['recent']] == ['Ivan Exemple', 'Abrau',
                                                   'Myanmar Yatai International Holding Group Co., LTD.']
    assert snap['recent'][1]['programs'] == ['EU-MARE', 'EU-RUS', 'SECO-UKRAINE']
    assert [t['name'] for t in snap['by_country']['MM']] == ['Myanmar Yatai International Holding Group Co., LTD.']
    assert snap['by_country']['UA'][0]['countries'] == ['RU', 'UA']
    assert snap['countries'][0] == {'code': 'RU', 'label': 'Russia', 'count': 23789}


def test_a_failing_download_says_so():
    from Flask.security_governance import opensanctions_public as osp
    out = osp.build_snapshot(session=_OSSession(fail=True))
    assert out['success'] is False and 'OpenSanctions' in out['error']


def test_a_snapshot_older_than_72_hours_is_not_served():
    from Flask.security_governance import opensanctions_public as osp
    snap = _snapshot()
    now = datetime.fromisoformat(snap['built_at'])
    assert osp.load_snapshot(lambda k: snap, now=now + timedelta(hours=71)) is snap
    assert osp.load_snapshot(lambda k: snap, now=now + timedelta(hours=73)) is None


def test_without_api_key_the_connector_serves_published_counts_not_a_hand_written_list(monkeypatch):
    from Flask.security_governance import opensanctions_public as osp
    from Flask.security_governance.opensanctions_connector import OpenSanctionsConnector
    monkeypatch.delenv('OPENSANCTIONS_API_KEY', raising=False)
    snap = _snapshot()
    monkeypatch.setattr(osp, 'load_snapshot', lambda *a, **k: snap)
    c = OpenSanctionsConnector()
    summ = c.get_sanctions_summary()
    # Avant : la liste de pays écrite dans le code, chaque pays avec ses « sanctions_regimes » et sans aucun compte
    assert summ['sanctioned_countries'][0] == {'country_code': 'RU', 'country_name': 'Russia', 'target_count': 23789}
    assert summ['version'] == '20261220134704-fpd'
    ru = c.get_sanctions_by_country('ru')
    assert ru['success'] and ru['total'] == 23789 and [p['name'] for p in ru['persons']] == ['Ivan Exemple']


def test_without_api_key_and_without_snapshot_the_connector_fails_instead_of_returning_zeros(monkeypatch):
    from Flask.security_governance import opensanctions_public as osp
    from Flask.security_governance.opensanctions_connector import OpenSanctionsConnector
    monkeypatch.delenv('OPENSANCTIONS_API_KEY', raising=False)
    monkeypatch.setattr(osp, 'load_snapshot', lambda *a, **k: None)
    out = OpenSanctionsConnector().get_sanctions_by_country('RU')
    # Avant : {'success': True, 'total': 0, …} — un zéro présenté comme une mesure
    assert out['success'] is False and out['error'].startswith('non disponible')


class _Direct:
    def __init__(self, name, ok=True):
        self.name, self.ok = name, ok

    def get_sdn_list(self, limit=50):
        if not self.ok:
            return {'success': False, 'error': 'source en échec'}
        return {'success': True, 'sdn_entries': [{'name': f'{self.name} 1', 'country': 'Russia'}]}

    get_sanctions_list = get_sdn_list


@pytest.fixture
def sanctions_env(monkeypatch):
    import Flask.security_governance as sg
    from Flask.security_governance import opensanctions_public as osp
    snap = _snapshot()
    monkeypatch.setattr(osp, 'load_snapshot', lambda *a, **k: snap)

    def connectors(failing=()):
        for attr, name in (('ofac_connector', 'OFAC'), ('eu_sanctions_connector', 'UE'),
                           ('un_sanctions_connector', 'ONU'), ('dg_tresor_connector', 'France')):
            monkeypatch.setattr(sg, attr, _Direct(name, ok=name not in failing))
    return sg, connectors


def test_with_four_direct_sources_opensanctions_stands_by_without_double_counting(sanctions_env):
    sg, connectors = sanctions_env
    connectors()
    out = sg._aggregate_direct_connectors(limit=10)
    status = {s['source']: s for s in out['sources_status']}
    assert status['OpenSanctions']['status'] == 'standby' and status['OpenSanctions']['total_available'] == 74846
    assert all(e['source'] != 'OpenSanctions' for e in out['data'])


def test_when_direct_sources_fail_opensanctions_brings_real_dated_entries(sanctions_env, monkeypatch):
    sg, connectors = sanctions_env
    connectors(failing=('UE', 'ONU'))
    monkeypatch.setattr(sg, '_sec_redis_get', lambda k: None, raising=False)
    monkeypatch.setattr(sg, '_sec_redis_set', lambda *a, **k: None, raising=False)
    out = sg.get_consolidated_sanctions_data()
    os_entries = [e for e in out['data'] if e['source'] == 'OpenSanctions']
    assert [e['nom'] for e in os_entries][:2] == ['Ivan Exemple', 'Abrau']
    assert os_entries[0]['pays_cible'] == 'Russia, UA' and os_entries[0]['date_entree_vigueur'] == '2026-12-19'
    assert all(e['severite'] is None for e in os_entries)
    assert [s['status'] for s in out['sources_status'] if s['source'] == 'OpenSanctions'] == ['success']


def test_an_entry_without_published_severity_has_none():
    import Flask.security_governance as sg
    # Avant : « Élevée » par défaut pour toute entrée
    assert sg._normalize_sanction_entry({'name': 'X'}, 'OFAC')['severite'] is None
    assert sg._normalize_sanction_entry({'name': 'X', 'severity': 'Moyenne'}, 'OFAC')['severite'] == 'Moyenne'


def test_the_snapshot_task_keeps_the_previous_snapshot_when_the_download_fails(monkeypatch):
    import Flask.tasks.security_tasks as st
    from Flask.security_governance import opensanctions_public as osp
    stored = {'sec:opensanctions:snapshot': 'précédent'}
    monkeypatch.setattr(st, '_redis_set', lambda k, v, ttl=None: stored.__setitem__(k, v))
    monkeypatch.setattr(st, '_redis_conn', lambda: None)
    monkeypatch.setattr(osp, 'build_snapshot', lambda *a, **k: {'success': False, 'error': 'OpenSanctions : 503'})
    out = st.refresh_opensanctions_snapshot()
    assert out == {'success': False, 'error': 'OpenSanctions : 503'} and stored['sec:opensanctions:snapshot'] == 'précédent'


# ── MITRE ATT&CK ─────────────────────────────────────────────────────────────────────────────────────────────────

def _rel(i, src, tgt, rel='uses', **kw):
    return {'type': 'relationship', 'id': f'relationship--{i}', 'source_ref': src, 'target_ref': tgt,
            'relationship_type': rel, **kw}


BUNDLE = {'objects': [
    {'type': 'intrusion-set', 'id': 'intrusion-set--a28', 'name': 'APT28', 'created': '2017-05-31T21:31:48.664Z',
     'modified': '2026-07-31T20:48:44.067Z', 'aliases': ['APT28', 'Fancy Bear', 'Sofacy', 'TG'],
     'description': "[APT28](https://attack.mitre.org/groups/G0007) is a threat group that has been attributed to "
                    "Russia's General Staff Main Intelligence Directorate (GRU).(Citation: NSA/FBI Drovorub August "
                    "2020) This group has been active since at least 2004.",
     'external_references': [{'source_name': 'mitre-attack', 'external_id': 'G0007',
                              'url': 'https://attack.mitre.org/groups/G0007'}]},
    {'type': 'intrusion-set', 'id': 'intrusion-set--laz', 'name': 'Lazarus Group', 'modified': '2026-03-01T00:00:00Z',
     'aliases': ['Lazarus Group', 'Lazarus', 'HIDDEN COBRA'], 'description': 'Lazarus Group is a North Korean group.',
     'external_references': [{'source_name': 'mitre-attack', 'external_id': 'G0032',
                              'url': 'https://attack.mitre.org/groups/G0032'}]},
    {'type': 'intrusion-set', 'id': 'intrusion-set--old', 'name': 'Revoked', 'revoked': True,
     'external_references': [{'source_name': 'mitre-attack', 'external_id': 'G9999'}]},
    {'type': 'attack-pattern', 'id': 'attack-pattern--1'}, {'type': 'attack-pattern', 'id': 'attack-pattern--2'},
    {'type': 'attack-pattern', 'id': 'attack-pattern--dep', 'x_mitre_deprecated': True},
    {'type': 'malware', 'id': 'malware--1'}, {'type': 'tool', 'id': 'tool--1'},
    {'type': 'campaign', 'id': 'campaign--1', 'name': '2025 Poland Wiper Attacks', 'first_seen': '2025-03-01T05:00:00Z',
     'last_seen': '2025-12-01T05:00:00Z'},
    _rel(1, 'intrusion-set--a28', 'attack-pattern--1'), _rel(2, 'intrusion-set--a28', 'attack-pattern--2'),
    _rel(3, 'intrusion-set--a28', 'attack-pattern--dep'), _rel(4, 'intrusion-set--a28', 'malware--1'),
    _rel(5, 'intrusion-set--a28', 'tool--1'), _rel(6, 'intrusion-set--laz', 'attack-pattern--1', revoked=True),
    _rel(7, 'campaign--1', 'intrusion-set--a28', 'attributed-to'),
]}


def test_attack_groups_carry_mitre_counts_campaigns_and_attribution_sentence():
    from Flask.security_governance import attack_groups as ag
    out = ag.parse_bundle(BUNDLE, '20.1', '2026-11-05')
    g = {x['attack_id']: x for x in out['groups']}
    assert set(g) == {'G0007', 'G0032'}                                  # le groupe révoqué n'y est pas
    assert g['G0007']['techniques'] == 2 and g['G0007']['software'] == 2  # technique dépréciée exclue
    assert g['G0032']['techniques'] == 0                                  # relation révoquée exclue
    assert g['G0007']['attribution'] == ("APT28 is a threat group that has been attributed to Russia's General Staff "
                                         "Main Intelligence Directorate (GRU).")
    assert g['G0007']['campaigns'] == [{'name': '2025 Poland Wiper Attacks', 'first_seen': '2025-03-01',
                                        'last_seen': '2025-12-01'}]
    assert out['source'] == 'MITRE ATT&CK (Enterprise ATT&CK 20.1)'


def test_a_press_mention_needs_a_cyber_context_and_the_whole_alias():
    from Flask.security_governance import attack_groups as ag
    groups = ag.parse_bundle(BUNDLE, '20.1')['groups']
    rows = [
        ('Fancy Bear hackers target embassy', '', datetime(2026, 12, 18)),
        ('Les pirates APT28 visent un ministère', '', datetime(2026, 12, 19)),
        ('Lazarus raised from the dead, says the priest', 'A homily on resurrection.', datetime(2026, 12, 19)),
        ('Report on APT280 malware', '', datetime(2026, 12, 20)),                # autre nom : pas APT28
        ('TG cyber attack', '', datetime(2026, 12, 20)),                          # alias de moins de 4 lettres
    ]
    assert ag.count_mentions(rows, groups) == {'G0007': {'count': 2, 'last': '2026-12-19'}}


class _Cursor:
    def __init__(self, rows, fail):
        self.rows, self.fail = rows, fail

    def execute(self, sql, params):
        if self.fail:
            raise RuntimeError('base illisible')

    def fetchall(self):
        return self.rows


class _Db:
    def __init__(self, rows=(), fail=False):
        self.rows, self.fail = list(rows), fail

    def get_connection(self):
        db = self

        class C:
            def cursor(self):
                return _Cursor(db.rows, db.fail)

            def close(self):
                pass
        return C()


def _apt_run(monkeypatch, db):
    from flask import Flask as _Flask
    import Flask.tasks.security_tasks as st
    from Flask.security_governance import attack_groups as ag
    stored = {ag.REDIS_KEY: ag.parse_bundle(BUNDLE, '20.1', '2026-11-05')}
    app = _Flask('apt_test')
    app.config['db_manager'] = db
    monkeypatch.setenv('ALIENVAULT_OTX_API_KEY', '')
    monkeypatch.setattr(st, '_get_app', lambda: app)
    monkeypatch.setattr(st, '_redis_get', lambda k: stored.get(k))
    monkeypatch.setattr(st, '_redis_set', lambda k, v, ttl=None: stored.__setitem__(k, v))
    monkeypatch.setattr(st, '_redis_conn', lambda: None)
    st.refresh_apt_threats()
    return stored['sec:threats:apt']


def test_apt_threats_are_the_attack_groups_without_invented_severity(monkeypatch):
    out = _apt_run(monkeypatch, _Db([('Fancy Bear hackers target embassy', '', datetime(2026, 12, 18))]))
    # Avant : huit groupes écrits dans le code, « severite » Critical/High, « iocs » = nombre de techniques inventé
    assert [r['attack_id'] for r in out['data']] == ['G0007', 'G0032']
    a28 = out['data'][0]
    assert a28['severite'] is None and a28['iocs'] is None and a28['techniques'] == 2
    assert a28['derniere_activite'] == '2025-12-01'
    assert a28['derniere_activite_source'] == 'campagne « 2025 Poland Wiper Attacks » (MITRE)'
    assert a28['mentions_presse_30j'] == 1 and a28['derniere_mention_presse'] == '2026-12-18'
    assert out['data'][1]['mentions_presse_30j'] == 0 and out['data'][1]['derniere_activite'] is None
    assert out['source'] == 'MITRE ATT&CK (Enterprise ATT&CK 20.1) + presse collectée'      # ni OTX (pas de clé)
    assert out['groups_mentioned_30d'] == 1


def test_an_unreadable_press_base_gives_no_count_not_zeros(monkeypatch):
    out = _apt_run(monkeypatch, _Db(fail=True))
    assert all(r['mentions_presse_30j'] is None for r in out['data'])
    assert out['groups_mentioned_30d'] is None and out['press_error']
    assert out['source'] == 'MITRE ATT&CK (Enterprise ATT&CK 20.1)'


def test_without_attack_reference_the_apt_task_fails_and_writes_nothing(monkeypatch):
    from flask import Flask as _Flask
    import Flask.tasks.security_tasks as st
    from Flask.security_governance import attack_groups as ag
    stored = {}
    monkeypatch.setattr(st, '_get_app', lambda: _Flask('apt_test'))
    monkeypatch.setattr(st, '_redis_get', lambda k: None)
    monkeypatch.setattr(st, '_redis_set', lambda k, v, ttl=None: stored.__setitem__(k, v))
    monkeypatch.setattr(st, '_redis_conn', lambda: None)
    monkeypatch.setattr(ag, 'fetch_groups', lambda *a, **k: {'success': False, 'error': 'MITRE ATT&CK : 503'})
    out = st.refresh_apt_threats()
    assert out == {'status': 'error', 'error': 'MITRE ATT&CK : 503'} and stored == {}


def test_the_ioc_route_counts_no_technique_as_an_indicator(monkeypatch):
    from flask import Flask as _Flask
    import Flask.security_governance as sg
    caches = {'sec:threats:apt': {'data': [{'menace': 'APT28', 'iocs': None, 'techniques': 93}]},
              'sec:threats:cve': {'data': [{'menace': 'CVE-1', 'iocs': 3, 'type': 'Vulnerabilité'}]}}
    monkeypatch.setattr(sg, '_sec_redis_get', lambda k: caches.get(k))
    app = _Flask('ioc_test')
    with app.test_request_context():
        resp = sg.get_iocs()
    d = resp.get_json()
    assert d['total_iocs'] == 3 and [x['menace'] for x in d['data']] == ['CVE-1']


def test_a_group_cited_yesterday_ranks_before_a_campaign_of_2017():
    from Flask.security_governance import attack_groups as ag
    attack = {'source': 's', 'groups': [
        {'attack_id': 'G1', 'name': 'Ancien', 'modified': '2025-01-01',
         'campaigns': [{'name': 'Triton', 'first_seen': '2017-01-01', 'last_seen': '2017-08-01'}]},
        {'attack_id': 'G2', 'name': 'Cité', 'modified': '2024-01-01', 'campaigns': []}]}
    recs = ag.build_threat_records(attack, {'G2': {'count': 1, 'last': '2026-12-19'}}, {}, '2026-12-20')
    assert [r['attack_id'] for r in recs] == ['G2', 'G1']
