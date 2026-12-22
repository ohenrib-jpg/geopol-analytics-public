"""Compteur des appels LLM distants (jour, modèle, origine, issue). Le quota gratuit de Gemini est partagé par une dizaine de
consommateurs dont plusieurs appellent l'API hors du budget du gouverneur : on mesure, on ne déduit plus de commentaires."""

import pytest
import requests

from Flask.services import llm_usage as lu
from Flask.services.remote_llm_service import RemoteLLMService


class FakeRedis:
    def __init__(self):
        self.h, self.ttl = {}, {}

    def hincrby(self, key, field, n):
        self.h.setdefault(key, {})
        self.h[key][field] = self.h[key].get(field, 0) + n

    def expire(self, key, ttl):
        self.ttl[key] = ttl

    def hgetall(self, key):
        return {k.encode(): str(v).encode() for k, v in self.h.get(key, {}).items()}


@pytest.fixture
def redis(monkeypatch):
    r = FakeRedis()
    monkeypatch.setattr(lu, '_redis', lambda: r)
    return r


def counts(redis):
    (day, fields), = redis.h.items()
    return fields


def test_record_counts_by_provider_model_origin_and_outcome(redis):
    lu.record('gemini', 'gemini-3.5-flash-lite', 'ok', origin='translation')
    lu.record('gemini', 'gemini-3.5-flash-lite', 'ok', origin='translation')
    lu.record('gemini', 'gemini-3.5-flash-lite', 'rate_limited', origin='event_detector')
    assert counts(redis) == {'gemini|gemini-3.5-flash-lite|translation|ok': 2, 'gemini|gemini-3.5-flash-lite|event_detector|rate_limited': 1}
    assert list(redis.ttl.values()) == [lu.TTL_SECONDS] and lu.TTL_SECONDS >= 7 * 86400


def test_origin_comes_from_the_enclosing_block_and_is_restored(redis):
    with lu.kind('economique-strategique'):
        lu.record('gemini', 'm', 'ok')
        with lu.kind('tradebot_analysis'):
            lu.record('gemini', 'm', 'ok')
        lu.record('gemini', 'm', 'ok')
    lu.record('gemini', 'm', 'ok')
    assert counts(redis) == {'gemini|m|economique-strategique|ok': 2, 'gemini|m|tradebot_analysis|ok': 1, 'gemini|m|unknown|ok': 1}


def test_outcome_classification():
    assert lu.outcome_of(status=200) == 'ok' and lu.outcome_of() == 'ok'
    assert lu.outcome_of(status=429) == 'rate_limited' and lu.outcome_of(error=RuntimeError('429 per-day quota')) == 'rate_limited'
    assert lu.outcome_of(error=ValueError('boom')) == 'error'


def test_failures_are_classified_by_cause():
    import requests
    from Flask.services.llm_routes import GeminiHTTPError
    assert lu.outcome_of(status=500) == 'server_error' and lu.outcome_of(status=503) == 'server_error'
    assert lu.outcome_of(error=GeminiHTTPError(503, 'm', 'The model is overloaded')) == 'server_error'
    assert lu.outcome_of(error=GeminiHTTPError(502, 'm', 'réponse vide (MAX_TOKENS)')) == 'empty'      # un 502 interne, pas une panne du fournisseur
    assert lu.outcome_of(error=GeminiHTTPError(400, 'm', 'Invalid JSON payload')) == 'client_error'
    assert lu.outcome_of(error=GeminiHTTPError(404, 'm', 'model not found')) == 'client_error'
    assert lu.outcome_of(error=requests.exceptions.ReadTimeout('Read timed out. (read timeout=30)')) == 'timeout'
    assert lu.outcome_of(error=GeminiHTTPError(429, 'm', 'Resource exhausted')) == 'rate_limited'
    assert lu.outcome_of(error=requests.exceptions.ConnectionError('Connection reset')) == 'error'
    assert lu.outcome_of(error=RuntimeError('500 Internal Server Error')) == 'server_error'            # code lu au début du message
    assert set(lu.OUTCOMES) >= {'ok', 'rate_limited', 'timeout', 'server_error', 'empty', 'client_error', 'error'}


def test_every_outcome_is_stored_and_summarised_under_its_own_name(redis):
    for outcome in ('timeout', 'server_error', 'empty', 'client_error'):
        lu.record('gemini', 'm', outcome, origin='x')
    lu.record('gemini', 'm', 'nimporte quoi', origin='x')                          # inconnu : « error », jamais perdu
    assert counts(redis) == {f'gemini|m|x|{o}': 1 for o in ('timeout', 'server_error', 'empty', 'client_error', 'error')}
    assert 'timeout 1' in lu.summary(lu.read(1, rc=redis)) and 'server_error 1' in lu.summary(lu.read(1, rc=redis))


def test_counting_never_raises_even_without_redis(monkeypatch):
    monkeypatch.setattr(lu, '_redis', lambda: None)
    lu.record('gemini', 'm', 'ok')                                    # pas de Redis : silence

    class Broken:
        def hincrby(self, *a):
            raise RuntimeError('redis down')
    lu.record('gemini', 'm', 'ok', rc=Broken())
    assert lu.read(2) == {}


def test_read_returns_the_last_days_most_recent_first(redis):
    lu.record('gemini', 'm', 'ok', origin='a', day='20261009')
    lu.record('gemini', 'm', 'ok', origin='a', day='20261008')
    data = lu.read(2, rc=redis)
    assert len(data) == 2 and all(isinstance(v, dict) for v in data.values())


def test_summary_shows_share_of_the_known_daily_limit_and_the_biggest_origin_first():
    data = {'20261009': {'gemini|gemini-3.5-flash-lite|tradebot_analysis|ok': 80, 'gemini|gemini-3.5-flash-lite|tradebot_analysis|rate_limited': 5,
                         'gemini|gemini-3.5-flash-lite|economique-strategique|ok': 12, 'gemini|gemini-3.8-flash|economique-strategique|ok': 2},
            '20261008': {}}
    text = lu.summary(data, lu.KNOWN_DAILY_LIMITS)
    assert 'gemini/gemini-3.5-flash-lite : 97 appel(s) sur 500 par jour (19 %)' in text
    assert 'gemini/gemini-3.8-flash : 2 appel(s) sur 20 par jour (10 %)' in text
    assert text.index('tradebot_analysis') < text.index('economique-strategique') and 'ok 80, rate_limited 5' in text
    assert 'aucun appel compté' in text


def test_cli_prints_the_measure_or_says_counting_starts_at_deployment(redis, capsys):
    assert lu._main(['--days', '1']) == 0 and 'le comptage démarre au déploiement' in capsys.readouterr().out
    lu.record('gemini', 'gemini-3.5-flash-lite', 'ok', origin='oracle')
    assert lu._main(['--days', '1']) == 0 and 'oracle' in capsys.readouterr().out


# ── Le service LLM compte chaque appel, avec l'origine demandée ──────────────────────────────────────────────

def make_service():
    svc = RemoteLLMService.__new__(RemoteLLMService)
    svc.api_keys_manager, svc.active_provider, svc.fallback_chain = None, 'gemini', []
    svc.providers = {'gemini': {'api_key': 'k', 'model': 'gemini-3.5-flash-lite', 'temperature': 0.7, 'max_tokens': 8192},
                     'openrouter': {'api_key': 'k', 'model': 'vendor/mid:free', 'temperature': 0.7, 'max_tokens': 8192}}
    return svc


def test_every_call_is_counted_including_rejected_ones_and_fallbacks(redis, monkeypatch):
    svc = make_service()
    monkeypatch.setattr(RemoteLLMService, '_models_cache', [{'id': 'vendor/mid:free', 'context_length': 131_072}])
    monkeypatch.setattr(RemoteLLMService, 'fetch_free_models', lambda self: [{'id': 'vendor/mid:free', 'context_length': 131_072}])

    def raw(self, provider_id, messages):
        if provider_id == 'gemini':
            raise requests.exceptions.HTTPError('429 quota exceeded per-day')
        return 'TEXTE'
    monkeypatch.setattr(RemoteLLMService, '_call_openai_compat_raw', raw)
    out = svc.generate_structured('s', 'u', report_type='economique-strategique', provider_id='gemini', max_tokens=8000)
    assert out['success'] and out['provider'] == 'openrouter'
    assert counts(redis) == {'gemini|gemini-3.5-flash-lite|economique-strategique|rate_limited': 1,
                             'gemini|gemini-3.1-flash-lite|economique-strategique|rate_limited': 1,    # modèle frère, refusé lui aussi
                             'openrouter|vendor/mid:free|economique-strategique|ok': 1}


def test_the_local_throttle_is_not_a_call_to_the_api(redis, monkeypatch):
    svc = make_service()

    def raw(self, provider_id, messages):
        raise requests.exceptions.HTTPError('429 Gemini RPM throttle (local)')
    monkeypatch.setattr(RemoteLLMService, '_call_openai_compat_raw', raw)
    with pytest.raises(requests.exceptions.HTTPError):
        svc._call_openai_compat('gemini', [{'role': 'user', 'content': 'x'}])
    assert redis.h == {}                                              # rien compté : aucun appel n'est parti vers Google


def test_generate_counts_the_origin_and_does_not_keep_the_requested_model(redis, monkeypatch):
    svc = make_service()
    seen = []

    def fake(self, provider_id, prompt, report_type):
        seen.append((self.providers[provider_id]['model'], lu.current_kind()))
        return {'success': True, 'content': 'ok', 'provider': provider_id, 'model': self.providers[provider_id]['model']}
    monkeypatch.setattr(RemoteLLMService, '_generate_with_provider', fake)
    out = svc.generate('p', report_type='omega_digest', provider_id='gemini', model='gemini-3.8-flash')
    assert out['success'] and seen == [('gemini-3.8-flash', 'omega_digest')]
    assert svc.providers['gemini']['model'] == 'gemini-3.5-flash-lite'      # l'essai n'est pas conservé pour les appels suivants
    assert lu.current_kind() == 'unknown'                                    # l'origine est rétablie


def test_a_redis_outage_is_remembered_so_llm_calls_are_not_slowed_down(monkeypatch):
    attempts = []

    def unreachable():
        attempts.append(1)
        return None
    monkeypatch.setattr(lu, '_redis', unreachable)
    monkeypatch.setattr(lu, '_down_until', 0.0)
    for _ in range(5):
        lu.record('gemini', 'm', 'ok')
    assert len(attempts) == 1                                          # une seule tentative, puis 30 s de silence
    monkeypatch.setattr(lu, '_down_until', 0.0)
    lu.record('gemini', 'm', 'ok')
    assert len(attempts) == 2
