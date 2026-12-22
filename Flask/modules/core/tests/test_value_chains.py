"""Chaînes de valeur thématiques (ébauche du 10 octobre 2026) : structure cohérente et signaux réels.

Chaque signal cité par un maillon doit être une clé que le système écrit ou lit déjà : une ébauche ne doit jamais renvoyer
vers une donnée qui n'existe pas.
"""

from pathlib import Path

from Flask.lib import value_chains as vc

ROOT = Path(__file__).resolve().parents[4]


def test_the_draft_is_structurally_consistent():
    assert vc.validate() == []
    assert set(vc.CHAINS) == {'ia', 'energie', 'sante', 'immobilier_consommation'}


def test_every_cited_signal_exists_in_the_code():
    keys = {k for chain in vc.CHAINS.values() for link in chain['links'].values() for k in link['signals']}
    keys |= {k for chain in vc.CHAINS.values() for link in chain['links'].values()
             for _, ks, _ in link.get('drivers', []) for k in ks}
    sources = [p.read_text(encoding='utf-8', errors='ignore') for p in (ROOT / 'Flask').rglob('*.py')
               if 'value_chains' not in p.name and '/tests/' not in p.as_posix()]
    missing = sorted(k for k in keys if not any(k in s for s in sources))
    assert missing == []


def test_untracked_tickers_are_listed_per_link():
    out = vc.untracked({'NVDA', 'TSM', 'ASML', 'AMD', 'AVGO', 'SMH'})
    assert 'ia:puces' not in out                                    # tout le maillon est suivi
    assert ('CAT', 'Caterpillar') in out['ia:equipement']
    assert vc.tickers('ia') <= vc.tickers()
