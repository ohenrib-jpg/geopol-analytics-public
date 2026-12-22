"""Aiguillage des appels Gemini par usage (chantier LLM, lot 1, 10 octobre 2026). gemini-3.5-flash-lite (500 requêtes/jour) est
réservé aux rapports et au Trade-Bot ; les petits appels fréquents partent sur Gemma 4 (14 400/jour), les traductions sur
3.1-flash-lite. Chaque modèle a son limiteur (fenêtre glissante de 60 s) et les petits appels ont un plafond journalier sur les
modèles rares."""

import json

import pytest
import requests

from Flask.services import llm_routes as lr
from Flask.services import llm_usage as lu
from Flask.services.remote_llm_service import RemoteLLMService

GEMMA, GEMMA31, LITE31, LITE35 = 'gemma-4-26b-a4b-it', 'gemma-4-31b-it', 'gemini-3.1-flash-lite', 'gemini-3.5-flash-lite'


@pytest.fixture(autouse=True)
def no_retry_pause(monkeypatch):
    """La pause avant la reprise de Gemma (1,5 s) ne ralentit pas les tests."""
    monkeypatch.setattr(lr, 'GEMMA_RETRY_PAUSE', 0)


class FakeRedis:
    """Hachages (compteur llm_usage) et ensembles triés (limiteur), avec un pipeline transactionnel minimal."""

    def __init__(self):
        self.h, self.z, self.ttl = {}, {}, {}

    # compteur
    def hincrby(self, key, field, n):
        self.h.setdefault(key, {})
        self.h[key][field] = self.h[key].get(field, 0) + n

    def hgetall(self, key):
        return {k.encode(): str(v).encode() for k, v in self.h.get(key, {}).items()}

    def expire(self, key, ttl):
        self.ttl[key] = ttl

    # limiteur
    def zremrangebyscore(self, key, lo, hi):
        self.z[key] = {m: s for m, s in self.z.get(key, {}).items() if not (lo <= s <= hi)}

    def zadd(self, key, mapping):
        self.z.setdefault(key, {}).update(mapping)

    def zrange(self, key, a, b):
        return [m.encode() for m, _ in sorted(self.z.get(key, {}).items(), key=lambda kv: kv[1])]

    def zrem(self, key, member):
        self.z.get(key, {}).pop(member, None)

    def pipeline(self):
        return FakePipeline(self)


class FakePipeline:
    def __init__(self, r):
        self.r, self.ops = r, []

    def __getattr__(self, name):
        def op(*args):
            self.ops.append((name, args))
            return self
        return op

    def execute(self):
        return [getattr(self.r, name)(*args) for name, args in self.ops]


@pytest.fixture
def redis(monkeypatch):
    r = FakeRedis()
    monkeypatch.setattr(lu, '_redis', lambda: r)
    return r


def counts(redis):
    return {k: v for fields in redis.h.values() for k, v in fields.items()}


@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    for name in ('LLM_ROUTE_LIGHT', 'LLM_ROUTE_TRANSLATION', 'LLM_ROUTE_RESERVED', 'GEMINI_FALLBACK_MODELS', 'LLM_LIGHT_DAILY_CAP'):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv('GEMINI_API_KEY', 'cle-test')


# ── Aiguillage ─────────────────────────────────────────────────────────────────────────────────────────────────

def test_small_frequent_calls_go_to_gemma_and_everything_else_stays_reserved():
    for origin in ('ds_agent_brief', 'event_detector', 'oracle', 'editorial', 'digest'):
        assert lr.usage_of(origin) == lr.LIGHT
    assert lr.usage_of('translation') == lr.TRANSLATION
    for origin in ('tradebot_analysis', 'tradebot_rebuttal', 'economique-strategique', 'geopolitical', 'general', None, ''):
        assert lr.usage_of(origin) == lr.RESERVED                       # tout appel non listé garde le comportement d'avant
    assert lr.chain(lr.LIGHT) == (GEMMA, LITE31)                        # 31B retiré : 500, 29 s puis délai dépassé à l'essai réel
    assert lr.chain(lr.TRANSLATION) == (LITE31, LITE35)
    assert lr.chain(lr.RESERVED) == (LITE35, LITE31)
    assert LITE35 not in lr.chain(lr.LIGHT)                              # le quota des rapports n'est jamais touché par un petit appel


def test_routes_can_be_overridden_from_the_environment(monkeypatch):
    monkeypatch.setenv('LLM_ROUTE_LIGHT', f'{GEMMA31}, {LITE31}')
    assert lr.chain(lr.LIGHT) == (GEMMA31, LITE31)
    monkeypatch.setenv('GEMINI_FALLBACK_MODELS', f'{LITE35}, gemini-3.8-flash')
    assert lr.chain(lr.RESERVED) == (LITE35, 'gemini-3.8-flash')        # frères de « reserved » : variable historique


def test_local_limits_are_80_percent_of_the_published_ones():
    assert lr.local_limits(GEMMA) == (24, 12_800) and lr.local_limits(GEMMA31) == (24, 12_800)
    assert lr.local_limits(LITE31) == (12, 200_000) and lr.local_limits(LITE35) == (12, 200_000)
    assert lr.local_limits('gemini-3.8-flash') == (4, None)
    assert lr.local_limits('vendor/other-model') == (None, None)


# ── Limiteur : fenêtre glissante de 60 s, requêtes et jetons ─────────────────────────────────────────────────────

def test_throttle_counts_requests_in_a_sliding_window_per_model(redis):
    assert all(lr.throttle(GEMMA, 100, now=1000 + i) is None for i in range(24))
    assert lr.throttle(GEMMA, 100, now=1030) == 'rpm'                    # 25e requête de la minute
    assert len(redis.z[lr.RPM_KEY.format(model=GEMMA)]) == 24            # le refus ne prend pas de place
    assert lr.throttle(GEMMA31, 100, now=1030) is None                   # autre modèle, autre quota
    assert lr.throttle(GEMMA, 100, now=1059.5) == 'rpm'                  # fenêtre glissante : les 24 sont encore dans la minute
    assert lr.throttle(GEMMA, 100, now=1060.5) is None                   # la première est sortie de la fenêtre


def test_throttle_counts_input_tokens_for_gemma(redis):
    assert lr.throttle(GEMMA, 6_000, now=10) is None
    assert lr.throttle(GEMMA, 6_000, now=11) is None
    assert lr.throttle(GEMMA, 1_000, now=12) == 'tpm'                    # 13 000 > 12 800 jetons dans la minute
    assert lr.throttle(GEMMA, 13_000, now=200) == 'prompt'               # ne passerait jamais, même fenêtre vide


def test_throttle_lets_calls_through_when_redis_is_down():
    assert lr.throttle(GEMMA, 100, rc=None) is None                      # conftest : _redis() → None
    assert lr.throttle(GEMMA, 20_000) == 'prompt'                        # la limite de taille, elle, ne dépend pas de Redis


# ── Plafond journalier des petits appels sur un modèle rare ──────────────────────────────────────────────────────

def seed_today(redis, fields):
    import time
    redis.h[lu.KEY.format(day=time.strftime('%Y%m%d', time.gmtime()))] = dict(fields)


def test_light_calls_are_capped_on_a_500_per_day_model(redis):
    seed_today(redis, {f'gemini|{LITE31}|event_detector|ok': 100, f'gemini|{LITE31}|ds_agent_brief|rate_limited': 49,
                       f'gemini|{LITE31}|economique-strategique|ok': 300})     # les rapports ne comptent pas dans le plafond
    assert lr.daily_calls(lr.LIGHT, LITE31) == 149 and lr.within_daily_cap(lr.LIGHT, LITE31)
    seed_today(redis, {f'gemini|{LITE31}|event_detector|ok': 100, f'gemini|{LITE31}|ds_agent_brief|ok': 50})
    assert not lr.within_daily_cap(lr.LIGHT, LITE31)
    assert lr.gate(LITE31, 500, origin='oracle').startswith('plafond journalier 150')
    assert lr.within_daily_cap(lr.LIGHT, GEMMA)                          # Gemma (14 400/jour) n'est pas plafonné
    assert lr.within_daily_cap(lr.RESERVED, LITE31)                      # ni les rapports


def test_the_daily_cap_can_be_raised(redis, monkeypatch):
    seed_today(redis, {f'gemini|{LITE31}|event_detector|ok': 150})
    monkeypatch.setenv('LLM_LIGHT_DAILY_CAP', '200')
    assert lr.within_daily_cap(lr.LIGHT, LITE31)


# ── Chaîne d'appels directs (DS_Agent, détecteur, traductions) ───────────────────────────────────────────────────

def scripted(monkeypatch, outcomes):
    """outcomes : {modèle: exception ou texte} ; retourne la liste des appels (modèle, délai)."""
    calls = []

    def fake(model, prompt, system=None, max_tokens=1024, temperature=0.4, timeout=60, api_key=None):
        calls.append((model, timeout))
        out = outcomes[model]
        if isinstance(out, Exception):
            raise out
        return out
    monkeypatch.setattr(lr, 'generate_content', fake)
    return calls


def test_chain_moves_on_after_an_empty_answer_and_counts_each_attempt(redis, monkeypatch):
    calls = scripted(monkeypatch, {GEMMA: lr.GeminiHTTPError(502, GEMMA, 'réponse vide (MAX_TOKENS)'), LITE31: 'BRIEF'})
    text, model = lr.gemini_generate('ds_agent_brief', 'prompt', system='sys')
    assert (text, model) == ('BRIEF', LITE31) and [m for m, _ in calls] == [GEMMA, LITE31]
    assert counts(redis) == {f'gemini|{GEMMA}|ds_agent_brief|empty': 1, f'gemini|{LITE31}|ds_agent_brief|ok': 1}


def test_quota_and_overload_move_on_along_an_explicit_chain(redis, monkeypatch):
    calls = scripted(monkeypatch, {GEMMA: lr.GeminiHTTPError(429, GEMMA, 'quota'),
                                   GEMMA31: lr.GeminiHTTPError(503, GEMMA31, 'overloaded'), LITE31: 'OK'})
    assert lr.gemini_generate('oracle', 'p', models=(GEMMA, GEMMA31, LITE31)) == ('OK', LITE31)
    # 429 : modèle suivant sans reprise ; 503 de Gemma : une reprise du même modèle, puis le suivant
    assert [m for m, _ in calls] == [GEMMA, GEMMA31, GEMMA31, LITE31]


def scripted_sequence(monkeypatch, outcomes):
    """outcomes : {modèle: [exception ou texte, …]} consommés à chaque appel ; retourne la liste des appels (modèle, délai)."""
    calls = []

    def fake(model, prompt, system=None, max_tokens=1024, temperature=0.4, timeout=60, api_key=None):
        calls.append((model, timeout))
        out = outcomes[model].pop(0)
        if isinstance(out, Exception):
            raise out
        return out
    monkeypatch.setattr(lr, 'generate_content', fake)
    return calls


def test_gemma_server_error_is_retried_once_on_the_same_model(redis, monkeypatch, caplog):
    """Journal du 15 octobre : 79 % des échecs de Gemma sont des « 500 Internal error encountered », qui reviennent vite."""
    caplog.set_level('INFO', logger=lr.logger.name)
    calls = scripted_sequence(monkeypatch, {GEMMA: [lr.GeminiHTTPError(500, GEMMA, 'Internal error encountered.'), 'BRIEF'], LITE31: ['NEVER']})
    assert lr.gemini_generate('ds_agent_brief', 'p') == ('BRIEF', GEMMA)
    assert [m for m, _ in calls] == [GEMMA, GEMMA]
    assert counts(redis) == {f'gemini|{GEMMA}|ds_agent_brief|server_error': 1, f'gemini|{GEMMA}|ds_agent_brief|ok': 1}
    assert 'nouvel essai' in caplog.text and 'réponse obtenue à la reprise' in caplog.text


def test_after_two_server_errors_the_next_model_takes_over(redis, monkeypatch):
    calls = scripted_sequence(monkeypatch, {GEMMA: [lr.GeminiHTTPError(500, GEMMA, 'x'), lr.GeminiHTTPError(503, GEMMA, 'y')], LITE31: ['OK']})
    assert lr.gemini_generate('ds_agent_brief', 'p') == ('OK', LITE31)
    assert [m for m, _ in calls] == [GEMMA, GEMMA, LITE31]                # une seule reprise, jamais deux
    assert counts(redis)[f'gemini|{GEMMA}|ds_agent_brief|server_error'] == 2


@pytest.mark.parametrize('error', [lr.GeminiHTTPError(429, GEMMA, 'quota'), lr.GeminiHTTPError(400, GEMMA, 'invalid'),
                                   lr.GeminiHTTPError(502, GEMMA, 'réponse vide (MAX_TOKENS)'),
                                   requests.exceptions.Timeout('Read timed out')])
def test_only_a_500_or_503_of_gemma_is_retried(redis, monkeypatch, error):
    calls = scripted_sequence(monkeypatch, {GEMMA: [error], LITE31: ['OK']})
    assert lr.gemini_generate('ds_agent_brief', 'p') == ('OK', LITE31)
    assert [m for m, _ in calls] == [GEMMA, LITE31]


def test_flash_lite_is_not_retried_on_a_503(redis, monkeypatch):
    calls = scripted_sequence(monkeypatch, {LITE31: [lr.GeminiHTTPError(503, LITE31, 'high demand')], LITE35: ['OK']})
    assert lr.gemini_generate('translation', 'p') == ('OK', LITE35)
    assert [m for m, _ in calls] == [LITE31, LITE35]


def test_no_retry_when_the_total_budget_would_not_leave_time_for_the_next_model(redis, monkeypatch):
    clock = [0.0]
    monkeypatch.setattr(lr.time, 'monotonic', lambda: clock[0])

    short = []

    def failing(model, prompt, system=None, max_tokens=1024, temperature=0.4, timeout=60, api_key=None):
        short.append(model)
        clock[0] += 3
        if model == GEMMA:
            raise lr.GeminiHTTPError(500, GEMMA, 'x')
        return 'OK'
    monkeypatch.setattr(lr, 'generate_content', failing)
    assert lr.gemini_generate('ds_agent_brief', 'p', total_timeout=12) == ('OK', LITE31)
    assert short == [GEMMA, LITE31]                                                      # 9 s restantes < 10 s (pause comprise) : pas de reprise
    clock[0] = 0
    calls = []

    def with_time(model, prompt, system=None, max_tokens=1024, temperature=0.4, timeout=60, api_key=None):
        calls.append(model)
        if model == GEMMA:
            raise lr.GeminiHTTPError(500, GEMMA, 'x')
        return 'OK'
    monkeypatch.setattr(lr, 'generate_content', with_time)
    assert lr.gemini_generate('ds_agent_brief', 'p', total_timeout=60) == ('OK', LITE31)
    assert calls == [GEMMA, GEMMA, LITE31]                                               # avec du temps, la reprise a lieu


def test_the_retry_goes_through_the_local_limiter_again(redis, monkeypatch):
    calls = scripted_sequence(monkeypatch, {GEMMA: [lr.GeminiHTTPError(500, GEMMA, 'x'), 'NEVER'], LITE31: ['OK']})
    gates = iter([None, 'limiteur rpm', None])
    monkeypatch.setattr(lr, 'gate', lambda model, tokens, origin=None, rc=None: next(gates))
    assert lr.gemini_generate('ds_agent_brief', 'p') == ('OK', LITE31)
    assert [m for m, _ in calls] == [GEMMA, LITE31]                      # le limiteur a refusé la reprise : aucun appel de plus


def test_gemma_has_a_shorter_timeout_than_the_other_models(redis, monkeypatch):
    calls = scripted_sequence(monkeypatch, {GEMMA: [lr.GeminiHTTPError(429, GEMMA, 'q')], LITE31: ['OK']})
    lr.gemini_generate('ds_agent_brief', 'p', timeout=60)
    assert calls == [(GEMMA, 20.0), (LITE31, 60)]
    monkeypatch.setenv('LLM_GEMMA_TIMEOUT', '8')
    calls = scripted_sequence(monkeypatch, {GEMMA: [lr.GeminiHTTPError(429, GEMMA, 'q')], LITE31: ['OK']})
    lr.gemini_generate('ds_agent_brief', 'p', timeout=60)
    assert calls[0] == (GEMMA, 8.0)
    monkeypatch.setenv('LLM_GEMMA_TIMEOUT', 'abc')
    assert lr.gemma_timeout() == lr.GEMMA_TIMEOUT_DEFAULT and lr.gemma_timeout() > 0
    calls = scripted_sequence(monkeypatch, {GEMMA: [lr.GeminiHTTPError(429, GEMMA, 'q')], LITE31: ['OK']})
    lr.gemini_generate('ds_agent_brief', 'p', timeout=10)
    assert calls[0] == (GEMMA, 10)                                       # jamais plus long que le délai demandé


def test_a_bad_request_moves_on_from_gemma_but_not_from_flash_lite(redis, monkeypatch):
    calls = scripted(monkeypatch, {GEMMA: lr.GeminiHTTPError(400, GEMMA, 'invalid'), LITE31: 'OK'})
    assert lr.gemini_generate('oracle', 'p') == ('OK', LITE31)
    calls = scripted(monkeypatch, {LITE31: lr.GeminiHTTPError(400, LITE31, 'invalid'), LITE35: 'OK'})
    with pytest.raises(lr.LLMRouteError):
        lr.gemini_generate('translation', 'p')                           # le prompt est en cause : son frère le refuserait aussi
    assert [m for m, _ in calls] == [LITE31]


def test_a_rejected_key_stops_the_chain(redis, monkeypatch):
    calls = scripted(monkeypatch, {GEMMA: lr.GeminiHTTPError(403, GEMMA, 'key'), GEMMA31: 'OK', LITE31: 'OK'})
    with pytest.raises(lr.LLMRouteError):
        lr.gemini_generate('event_detector', 'p')
    assert [m for m, _ in calls] == [GEMMA]                              # même clé pour tous les modèles


def test_timeouts_move_on_within_the_total_budget(redis, monkeypatch):
    clock = [0.0]
    monkeypatch.setattr(lr.time, 'monotonic', lambda: clock[0])
    calls = []

    def slow(model, prompt, system=None, max_tokens=1024, temperature=0.4, timeout=60, api_key=None):
        calls.append((model, timeout))
        clock[0] += 100
        raise requests.exceptions.Timeout('read timeout')
    monkeypatch.setattr(lr, 'generate_content', slow)
    with pytest.raises(lr.LLMRouteError):
        lr.gemini_generate('translation', 'p', timeout=120, total_timeout=150)
    assert calls == [(LITE31, 120), (LITE35, 50)]                       # le second modèle n'a que le reste du budget


def test_capped_or_throttled_models_are_skipped_without_an_api_call(redis, monkeypatch):
    seed_today(redis, {f'gemini|{LITE31}|event_detector|ok': 150})
    calls = scripted(monkeypatch, {GEMMA: lr.GeminiHTTPError(429, GEMMA, 'q'), LITE31: 'NEVER'})
    with pytest.raises(lr.LLMRouteError) as err:
        lr.gemini_generate('event_detector', 'p')
    assert [m for m, _ in calls] == [GEMMA] and 'plafond journalier' in str(err.value)
    assert f'gemini|{LITE31}|event_detector|error' not in counts(redis)


def test_a_prompt_too_big_for_gemma_goes_straight_to_flash_lite(redis, monkeypatch):
    calls = scripted(monkeypatch, {GEMMA: 'NO', GEMMA31: 'NO', LITE31: 'OK'})
    assert lr.gemini_generate('oracle', 'x' * 60_000) == ('OK', LITE31)  # ≈ 19 000 jetons > 12 800 par minute
    assert [m for m, _ in calls] == [LITE31]


def test_no_key_means_no_call(monkeypatch):
    monkeypatch.delenv('GEMINI_API_KEY')
    with pytest.raises(lr.LLMRouteError):
        lr.gemini_generate('oracle', 'p')


# ── Requête native generateContent ───────────────────────────────────────────────────────────────────────────────

class FakeResponse:
    def __init__(self, status, payload):
        self.status_code, self._payload, self.text = status, payload, json.dumps(payload)

    def json(self):
        return self._payload


def capture_post(monkeypatch, response):
    seen = {}

    def post(url, json=None, timeout=None, headers=None):
        seen.update(url=url, body=json, timeout=timeout, headers=headers)
        return response
    monkeypatch.setattr(lr.requests, 'post', post)
    return seen


def ok_payload(*parts, finish='STOP'):
    return {'candidates': [{'content': {'parts': list(parts)}, 'finishReason': finish}]}


def test_gemma_gets_the_system_prompt_inside_the_text_and_the_key_in_a_header(monkeypatch):
    seen = capture_post(monkeypatch, FakeResponse(200, ok_payload({'text': 'Réponse'})))
    assert lr.generate_content(GEMMA, 'Question', system='Consigne', max_tokens=300, temperature=0.2, timeout=30) == 'Réponse'
    assert seen['url'].endswith(f'/models/{GEMMA}:generateContent') and 'key=' not in seen['url']
    assert seen['headers']['x-goog-api-key'] == 'cle-test'
    assert 'systemInstruction' not in seen['body']                       # Gemma refuse l'instruction système
    assert seen['body']['contents'][0]['parts'][0]['text'] == 'Consigne\n\nQuestion'
    assert seen['body']['generationConfig'] == {'maxOutputTokens': 300, 'temperature': 0.2,
                                                'thinkingConfig': {'thinkingLevel': 'minimal'}} and seen['timeout'] == 30


def test_gemma_thinking_is_set_to_minimal_and_never_sent_to_gemini(monkeypatch):
    monkeypatch.delenv('LLM_GEMMA_THINKING', raising=False)
    seen = capture_post(monkeypatch, FakeResponse(200, ok_payload({'text': 'R'})))
    lr.generate_content(GEMMA, 'q')
    assert seen['body']['generationConfig']['thinkingConfig'] == {'thinkingLevel': 'minimal'}
    lr.generate_content(LITE31, 'q')
    assert 'thinkingConfig' not in seen['body']['generationConfig']          # Gemini garde son comportement
    monkeypatch.setenv('LLM_GEMMA_THINKING', 'off')
    lr.generate_content(GEMMA, 'q')
    assert 'thinkingConfig' not in seen['body']['generationConfig']


def test_a_model_refusing_the_thinking_setting_is_called_again_without_it(monkeypatch):
    monkeypatch.delenv('LLM_GEMMA_THINKING', raising=False)
    bodies = []
    answers = [FakeResponse(400, {'error': {'message': 'Thinking level is not supported for this model.'}}),
               FakeResponse(200, ok_payload({'text': 'Réponse'}))]

    def post(url, json=None, timeout=None, headers=None):
        bodies.append(__import__('copy').deepcopy(json))
        return answers.pop(0)
    monkeypatch.setattr(lr.requests, 'post', post)
    assert lr.generate_content(GEMMA31, 'q') == 'Réponse'
    assert 'thinkingConfig' in bodies[0]['generationConfig'] and 'thinkingConfig' not in bodies[1]['generationConfig']


def test_gemini_gets_a_real_system_instruction(monkeypatch):
    seen = capture_post(monkeypatch, FakeResponse(200, ok_payload({'text': 'R'})))
    lr.generate_content(LITE31, 'Question', system='Consigne')
    assert seen['body']['systemInstruction'] == {'parts': [{'text': 'Consigne'}]}
    assert seen['body']['contents'][0]['parts'][0]['text'] == 'Question'


def test_reasoning_parts_are_removed_from_the_answer(monkeypatch):
    capture_post(monkeypatch, FakeResponse(200, ok_payload({'text': 'je réfléchis', 'thought': True},
                                                           {'text': '<think>brouillon</think>Réponse '}, {'text': 'finale'})))
    assert lr.generate_content(GEMMA, 'q') == 'Réponse finale'


def test_errors_carry_the_http_status_first(monkeypatch):
    capture_post(monkeypatch, FakeResponse(429, {'error': {'message': 'Resource exhausted'}}))
    with pytest.raises(lr.GeminiHTTPError) as err:
        lr.generate_content(GEMMA, 'q')
    assert err.value.status == 429 and str(err.value).startswith('429 ') and 'Resource exhausted' in str(err.value)
    assert isinstance(err.value, requests.exceptions.HTTPError) and err.value.response.status_code == 429
    capture_post(monkeypatch, FakeResponse(200, {'promptFeedback': {'blockReason': 'SAFETY'}}))
    with pytest.raises(lr.GeminiHTTPError) as err:
        lr.generate_content(GEMMA, 'q')
    assert err.value.status == 502 and 'SAFETY' in str(err.value)       # réponse vide : le modèle suivant a sa chance


# ── RemoteLLMService suit l'usage du report_type ─────────────────────────────────────────────────────────────────

def make_service(monkeypatch, behaviour):
    calls = []
    svc = RemoteLLMService.__new__(RemoteLLMService)
    svc.api_keys_manager, svc.active_provider, svc.fallback_chain = None, 'gemini', []
    svc.providers = {'gemini': {'api_key': 'k', 'model': LITE35, 'temperature': 0.7, 'max_tokens': 8192}}
    monkeypatch.setattr(RemoteLLMService, '_models_cache', [])
    monkeypatch.setattr(RemoteLLMService, 'fetch_free_models', lambda self: [])

    def raw(self, provider_id, messages):
        model = self.providers[provider_id]['model']
        calls.append(model)
        return behaviour(model)
    monkeypatch.setattr(RemoteLLMService, '_call_openai_compat_raw', raw)
    return svc, calls


def test_oracle_and_editorial_use_the_light_chain_and_leave_the_configured_model_alone(monkeypatch):
    def behaviour(model):
        if model == GEMMA:
            raise requests.exceptions.HTTPError(f'429 {GEMMA}: quota')
        return 'SCENARIOS'
    svc, calls = make_service(monkeypatch, behaviour)
    out = svc.generate_structured('s', 'u', report_type='oracle', max_tokens=1024, temperature=0.4)
    assert out['success'] and out['model'] == LITE31 and calls == [GEMMA, LITE31]
    assert svc.providers['gemini']['model'] == LITE35                    # modèle des rapports rétabli


def test_the_light_chain_never_falls_back_on_the_reports_model(monkeypatch):
    def behaviour(model):
        raise requests.exceptions.HTTPError(f'429 {model}: quota')
    svc, calls = make_service(monkeypatch, behaviour)
    out = svc.generate_structured('s', 'u', report_type='editorial', max_tokens=600)
    assert not out['success'] and calls == [GEMMA, LITE31]


def test_a_gemma_bad_request_tries_the_next_model(monkeypatch):
    def behaviour(model):
        if model == GEMMA:
            raise requests.exceptions.HTTPError(f'400 {GEMMA}: invalid argument')
        return 'OK'
    svc, calls = make_service(monkeypatch, behaviour)
    assert svc.generate_structured('s', 'u', report_type='digest', max_tokens=800)['model'] == LITE31


def test_reports_and_tradebot_keep_the_configured_model_first(monkeypatch):
    svc, calls = make_service(monkeypatch, lambda model: 'OK')
    for report_type in ('tradebot_analysis', 'economique-strategique'):
        assert svc.generate_structured('s', 'u', report_type=report_type, max_tokens=8000)['model'] == LITE35
    assert svc.generate_structured('s', 'u', report_type='oracle', model='gemini-3.8-flash', max_tokens=8000)['model'] == \
        'gemini-3.8-flash'                                               # un modèle demandé explicitement prime sur l'usage


def test_gemma_goes_through_the_native_api_with_the_system_prompt(monkeypatch):
    seen = {}

    def native(model, prompt, system=None, max_tokens=1024, temperature=0.4, timeout=60, api_key=None):
        seen.update(model=model, prompt=prompt, system=system, max_tokens=max_tokens, api_key=api_key)
        return 'NATIVE'
    monkeypatch.setattr(lr, 'generate_content', native)
    svc = RemoteLLMService.__new__(RemoteLLMService)
    svc.providers = {'gemini': {'api_key': 'k', 'model': GEMMA, 'temperature': 0.4, 'max_tokens': 1000,
                                'base_url': 'https://unused'}}
    out = svc._call_openai_compat_raw('gemini', [{'role': 'system', 'content': 'S'}, {'role': 'user', 'content': 'U'}])
    assert out == 'NATIVE' and seen == {'model': GEMMA, 'prompt': 'U', 'system': 'S', 'max_tokens': 1000, 'api_key': 'k'}


def test_a_local_refusal_is_not_counted_and_does_not_trip_the_circuit_breaker(redis, monkeypatch):
    import Flask.services.remote_llm_service as rls
    seed_today(redis, {f'gemini|{LITE31}|editorial|ok': 150})
    monkeypatch.setattr(lr, 'generate_content', lambda *a, **k: (_ for _ in ()).throw(lr.GeminiHTTPError(429, a[0], 'quota')))
    monkeypatch.setattr(rls, '_CONSECUTIVE_429_COUNT', 0)
    monkeypatch.setattr(rls, '_GLOBAL_COOLDOWN_UNTIL', 0.0)
    svc = RemoteLLMService.__new__(RemoteLLMService)
    svc.api_keys_manager, svc.active_provider, svc.fallback_chain = None, 'gemini', []
    svc.providers = {'gemini': {'api_key': 'k', 'model': LITE35, 'temperature': 0.7, 'max_tokens': 8192,
                                'base_url': 'https://unused'}}
    monkeypatch.setattr(RemoteLLMService, '_models_cache', [])
    for _ in range(4):
        out = svc.generate_structured('s', 'u', report_type='editorial', max_tokens=600)
        assert not out['success'] and 'plafond journalier' in out['error']
    assert rls._CONSECUTIVE_429_COUNT == 0 and rls._GLOBAL_COOLDOWN_UNTIL == 0.0     # les rapports ne sont pas bloqués
    assert f'gemini|{LITE31}|editorial|rate_limited' not in counts(redis)            # aucun appel n'est parti vers Google
    assert counts(redis)[f'gemini|{GEMMA}|editorial|rate_limited'] == 4


# ── Appelants directs ────────────────────────────────────────────────────────────────────────────────────────────

def test_event_detector_validates_through_the_light_chain(monkeypatch):
    from Flask.tasks import event_detector_tasks as ed
    seen = {}

    def fake(origin, prompt, **kw):
        seen.update(origin=origin, **kw)
        return '[{"valid": true, "label": "Frappes au Soudan", "confidence": 0.82, "location": "Soudan"},' \
               ' {"valid": false}]', GEMMA
    monkeypatch.setattr(lr, 'gemini_generate', fake)
    cands = [{'type': 'conflict_escalation', 'location': 'Sudan', 'article_count': 5, 'keywords': ['frappe'], 'confidence': 0.6},
             {'type': 'protest', 'location': 'X', 'article_count': 2, 'keywords': ['k'], 'confidence': 0.4}]
    out = ed._validate_with_llm(cands, {'status': 'HIGH', 'metrics': {}})
    assert seen['origin'] == 'event_detector' and seen['max_tokens'] == 1000 and seen['total_timeout'] == 75
    # le lieu reste celui du détecteur (audit OMEGA, addendum 19 : le modèle traduisait « Chine » en « China » et
    # faisait deux histoires d'une) ; le libellé vient du modèle, la confiance aussi, sans dépasser celle que les sources
    # indépendantes établissent (addendum 76 : 0,82 du modèle, plafonnée à 0,6)
    assert [(c['label'], c['confidence'], c['location']) for c in out] == [('Frappes au Soudan', 0.6, 'Sudan')]


def test_event_detector_retains_nothing_when_no_model_answers(monkeypatch):
    from Flask.tasks import event_detector_tasks as ed

    def fail(origin, prompt, **kw):
        raise lr.LLMRouteError('tous en quota')
    monkeypatch.setattr(lr, 'gemini_generate', fail)
    cands = [{'type': 'conflict_escalation', 'location': 'Sudan', 'article_count': 5, 'keywords': ['frappe'], 'confidence': 0.6}]
    # rien n'entre sans validation (audit OMEGA, addendum 22 : le repli « pattern-only » acceptait tout en silence)
    assert ed._validate_with_llm(cands, {}) is None


def test_translation_uses_its_own_chain_within_the_task_time_limit(monkeypatch):
    from Flask.tasks import translation_tasks as tt
    seen = {}

    def fake(origin, prompt, **kw):
        seen.update(origin=origin, prompt=prompt, **kw)
        return '<p>' + 'Texte traduit. ' * 20 + '</p>', LITE31
    monkeypatch.setattr(lr, 'gemini_generate', fake)
    out = tt._translate_with_gemini('<p>Original report</p>', 'en', 'fr')
    assert out.startswith('<p>Texte traduit.') and seen['origin'] == 'translation'
    assert seen['max_tokens'] == 65536 and seen['timeout'] == 120 and seen['total_timeout'] == 240
    assert 240 + 120 < 390                                               # chaîne Gemini + OpenRouter sous la limite douce de la tâche
    assert seen['prompt'].endswith('Translate this report to French:\n\n<p>Original report</p>')


# ── Brief DS_Agent : Gemma d'abord, OpenRouter nommé, modèle local en dernier recours ───────────────────────────────

@pytest.fixture
def daemon_module(monkeypatch):
    """daemon_analyzer chargé par son chemin, composants DS_Agent remplacés ; sys.path rétabli après le test."""
    import importlib.util
    import sys
    import types
    from pathlib import Path
    from unittest.mock import MagicMock
    monkeypatch.setattr(sys, 'path', list(sys.path))
    for name in ('omega_bridge', 'rag_bridge', 'indicators_client', 'cross_analyzer', 'emergent_detector', 'alert_dispatcher',
                 'omega_reporter'):
        monkeypatch.setitem(sys.modules, name, MagicMock())
    built = []

    class FakeClient:
        def __init__(self, provider=None, model=None):
            self.provider, self.api_key = provider, 'k'
            built.append(provider)

        def generate(self, system, user, **kw):
            return ''                                                    # OpenRouter ne répond rien d'utilisable
    monkeypatch.setitem(sys.modules, 'llm_client', types.SimpleNamespace(LLMClient=FakeClient))
    path = Path(__file__).resolve().parents[4] / 'DS_Agent' / 'daemon_analyzer.py'
    spec = importlib.util.spec_from_file_location('ds_agent_daemon_under_test', path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    mod.built_clients = built
    return mod


def test_ds_agent_brief_uses_the_light_chain_before_anything_else(daemon_module, monkeypatch):
    posts = []
    monkeypatch.setattr(requests, 'post', lambda *a, **k: posts.append(a[0]))
    seen = {}

    def fake(origin, prompt, system=None, **kw):
        seen.update(origin=origin, system=system, **kw)
        return '[FR] Quatre phrases de synthèse. [EN] Four summary sentences.', GEMMA
    monkeypatch.setattr(lr, 'gemini_generate', fake)
    daemon = daemon_module.DaemonAnalyzer.__new__(daemon_module.DaemonAnalyzer)
    brief = daemon._generate_llm_brief({'direction': 'STABLE'}, {}, [], [])
    assert brief.startswith('[FR]') and seen['origin'] == 'ds_agent_brief' and seen['system'].startswith('Tu es EMMA')
    assert posts == [] and daemon_module.built_clients == []           # ni le serveur local ni OpenRouter n'ont été sollicités


def test_ds_agent_brief_reaches_the_local_model_only_after_every_remote_option(daemon_module, monkeypatch):
    order = []

    def fail(origin, prompt, **kw):
        order.append('gemini')
        raise lr.LLMRouteError('tous en quota')
    monkeypatch.setattr(lr, 'gemini_generate', fail)
    monkeypatch.delenv('OLLAMA_CLOUD_API_KEY', raising=False)
    monkeypatch.delenv('DISABLE_LOCAL_LLM', raising=False)

    class LocalResponse:
        def raise_for_status(self):
            pass

        def json(self):
            return {'content': '[FR] Brief local de secours, quatre phrases. [EN] Local fallback brief, four sentences.'}

    def post(url, **kw):
        order.append('local' if 'localhost' in url else url)
        return LocalResponse()
    monkeypatch.setattr(requests, 'post', post)
    daemon = daemon_module.DaemonAnalyzer.__new__(daemon_module.DaemonAnalyzer)
    brief = daemon._generate_llm_brief({'direction': 'STABLE'}, {}, [], [])
    assert brief.startswith('[FR] Brief local')
    assert order == ['gemini', 'local'] and daemon_module.built_clients == ['openrouter']   # OpenRouter nommé, essayé entre les deux


def big_snapshot():
    """Forme des réponses réelles d'IndicatorsClient.get_all() : réponses d'API entières sous chaque domaine."""
    return {
        'economic': {'success': True, 'timestamp': 1.0,
                     'indices': {f'IDX{i}': {'price': 7800.5 + i, 'change_pct': -0.4, 'history': [7800.0 + j for j in range(300)]}
                                 for i in range(40)},
                     'commodities': [{'name': f'C{i}', 'value': 80.1 + i, 'change': 1.2, 'series': list(range(200))} for i in range(30)]},
        'geopolitical': {'success': True,
                         'conflicts': {'type': 'FeatureCollection',
                                       'features': [{'type': 'Feature', 'geometry': {'type': 'Point', 'coordinates': [30.1, 15.2]},
                                                     'properties': {'country': 'Sudan', 'fatalities': 3, 'notes': 'x' * 300}}
                                                    for _ in range(2000)]},
                         'death_stats': {'day': 41, 'week': 380, 'month': 1520}},
        'social': {'success': True, 'osome_metrics': {'total_posts': 120345, 'nodes': [{'id': i} for i in range(5000)]}},
        'flux': {'success': True, 'alerts': [{'material': 'Lithium', 'severity': 'HIGH', 'detail': 'y' * 500}] * 50,
                 'hhi': {'value': 0.42, 'material': 'Lithium'}},
        'thematic': {'success': True, 'themes_list': [{'name': f'theme {i}', 'keywords': ['k'] * 40} for i in range(500)],
                     'themes_count': 500},
        'timestamp': 1728530000.0, 'timestamp_iso': '2026-10-10T02:45:00Z',
    }


def test_compact_values_keeps_a_few_values_and_the_sizes_within_budget(daemon_module):
    text = daemon_module._compact_values(big_snapshot()['geopolitical'])
    assert len(text) <= 320 and 'conflicts.features : 2000 élément(s)' in text and 'country=Sudan' in text
    assert 'coordinates' not in text and 'x' * 50 not in text
    econ = daemon_module._compact_values(big_snapshot()['economic'])
    assert len(econ) <= 320 and 'indices.IDX0.price=7800' in econ and 'history : 300 élément(s)' in econ
    assert daemon_module._compact_values({'success': False}) == 'aucune valeur'


def test_the_brief_prompt_now_fits_gemma_and_gemma_answers_it(daemon_module, monkeypatch):
    calls = scripted(monkeypatch, {GEMMA: '[FR] Brief de Gemma, quatre phrases. [EN] Gemma brief, four sentences.'})
    seen = {}
    real = lr.gemini_generate

    def spy(origin, prompt, system=None, **kw):
        seen.update(prompt=prompt, system=system)
        return real(origin, prompt, system=system, **kw)
    monkeypatch.setattr(lr, 'gemini_generate', spy)
    monkeypatch.setattr(requests, 'post', lambda *a, **k: pytest.fail('aucun autre appel ne doit partir'))
    daemon = daemon_module.DaemonAnalyzer.__new__(daemon_module.DaemonAnalyzer)
    brief = daemon._generate_llm_brief({'direction': 'STABLE'}, big_snapshot(), [], [])
    assert brief.startswith('[FR] Brief de Gemma') and [m for m, _ in calls] == [GEMMA]
    tokens = lr.estimate_tokens(seen['system'] + seen['prompt'])
    assert tokens < lr.local_limits(GEMMA)[1] and len(seen['prompt']) < 6000
    assert 'conflicts.features : 2000 élément(s)' in seen['prompt'] and 'Victimes' not in seen['prompt']


def test_a_model_skipped_by_the_local_gate_is_logged(redis, monkeypatch, caplog):
    scripted(monkeypatch, {GEMMA: 'NO', GEMMA31: 'NO', LITE31: 'OK'})
    with caplog.at_level('INFO', logger='Flask.services.llm_routes'):
        lr.gemini_generate('oracle', 'x' * 60_000)
    assert f'{GEMMA} écarté (limiteur prompt' in caplog.text
