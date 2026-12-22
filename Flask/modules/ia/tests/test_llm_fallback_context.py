"""Repli LLM : un modèle de secours doit pouvoir lire le prompt (audit rapports, 9 octobre 2026). Le prompt d'un rapport pèse ~55 000
jetons d'articles ; les modèles gratuits de secours ont souvent 32 000 à 131 000 jetons de contexte."""

import pytest
import requests

from Flask.services.remote_llm_service import RemoteLLMService

SMALL = {'id': 'vendor/small-32k:free', 'context_length': 32_768, 'max_completion_tokens': 16_000}
MID = {'id': 'vendor/mid-131k:free', 'context_length': 131_072, 'max_completion_tokens': 8_000}
BIG = {'id': 'vendor/big-1m:free', 'context_length': 1_048_576, 'max_completion_tokens': 4_096}


def make_service(monkeypatch, free_models, calls, extra_providers=None):
    svc = RemoteLLMService.__new__(RemoteLLMService)
    svc.api_keys_manager = None
    svc.providers = {
        'gemini': {'api_key': 'k', 'model': 'gemini-3.5-flash-lite', 'temperature': 0.7, 'max_tokens': 8192},
        'openrouter': {'api_key': 'k', 'model': 'vendor/configured:free', 'temperature': 0.7, 'max_tokens': 8192},
    }
    svc.providers.update(extra_providers or {})
    svc.active_provider, svc.fallback_chain = 'gemini', []
    monkeypatch.setattr(RemoteLLMService, '_models_cache', list(free_models))
    monkeypatch.setattr(RemoteLLMService, 'fetch_free_models', lambda self: list(free_models))

    def fake_call(self, provider_id, messages):
        calls.append((provider_id, self.providers[provider_id]['model']))
        if provider_id == 'gemini':
            raise requests.exceptions.HTTPError('429 quota exceeded per-day')
        return 'REPORT TEXT'
    monkeypatch.setattr(RemoteLLMService, '_call_openai_compat', fake_call)
    return svc


def run(svc, chars):
    return svc.generate_structured('system', 'x' * chars, report_type='economique-strategique', provider_id='gemini',
                                   model='gemini-3.5-flash-lite', max_tokens=16000)


def test_large_report_prompt_skips_fallback_models_too_small_to_read_it(monkeypatch):
    calls = []
    out = run(make_service(monkeypatch, [SMALL, MID, BIG], calls), 200_000)          # ≈ 62 000 jetons
    assert out['success'] and out['model'] == MID['id'] and out['fallback_from'] == 'gemini'
    assert calls == [('gemini', 'gemini-3.5-flash-lite'), ('gemini', 'gemini-3.1-flash-lite'), ('openrouter', MID['id'])]
    assert (('openrouter', SMALL['id']) not in calls)                                   # le modèle de 32k n'est même pas essayé


def test_small_prompt_may_still_use_a_small_model(monkeypatch):
    calls = []
    out = run(make_service(monkeypatch, [SMALL, MID], calls), 5_000)
    assert out['success'] and out['model'] == SMALL['id']


def test_no_fallback_model_large_enough_means_an_explicit_failure_not_a_burst_of_400s(monkeypatch):
    calls = []
    out = run(make_service(monkeypatch, [SMALL, dict(SMALL, id='vendor/other-32k:free')], calls), 200_000)
    assert not out['success'] and calls == [('gemini', 'gemini-3.5-flash-lite'), ('gemini', 'gemini-3.1-flash-lite')]
    assert all(p != 'openrouter' for p, _ in calls)                                     # aucun appel inutile aux petits modèles


def test_discovery_failure_falls_back_to_the_configured_openrouter_model(monkeypatch):
    calls = []
    out = run(make_service(monkeypatch, [], calls), 5_000)
    assert out['success'] and calls[-1] == ('openrouter', 'vendor/configured:free')


def test_last_resort_providers_are_skipped_when_their_window_is_too_small(monkeypatch):
    calls = []
    extra = {'ollama_cloud': {'api_key': 'k', 'model': 'qwen3.5', 'temperature': 0.7, 'max_tokens': 8192}}     # 131 072 jetons
    svc = make_service(monkeypatch, [SMALL], calls, extra)
    out = run(svc, 200_000)                                                           # 62 000 jetons : tient dans 131 072
    assert out['success'] and out['provider'] == 'ollama_cloud'
    calls.clear()
    out = run(svc, 450_000)                                                           # 140 000 jetons : ne tient pas
    assert not out['success'] and all(p != 'ollama_cloud' for p, _ in calls)


def test_token_estimate_counts_every_message():
    assert RemoteLLMService.estimate_prompt_tokens([{'content': 'a' * 3200}, {'content': 'b' * 3200}]) == 2200
    assert RemoteLLMService.estimate_prompt_tokens([]) == 200


# ── Un modèle demandé pour UN appel ne reste pas actif pour les suivants ──────────────────────────────────────

def test_model_override_applies_to_the_call_only(monkeypatch):
    seen = []
    svc = RemoteLLMService.__new__(RemoteLLMService)
    svc.api_keys_manager, svc.active_provider, svc.fallback_chain = None, 'gemini', []
    svc.providers = {'gemini': {'api_key': 'k', 'model': 'gemini-3.5-flash-lite', 'temperature': 0.7, 'max_tokens': 8192}}
    monkeypatch.setattr(RemoteLLMService, '_call_openai_compat', lambda self, pid, msgs: seen.append(self.providers[pid]['model']) or 'OK')
    first = svc.generate_structured('s', 'u', provider_id='gemini', model='gemini-3.8-flash', max_tokens=8000)
    assert first['success'] and first['model'] == 'gemini-3.8-flash'
    assert svc.providers['gemini']['model'] == 'gemini-3.5-flash-lite'                 # rétabli après l'appel
    second = svc.generate_structured('s', 'u', provider_id='gemini', model='', max_tokens=8000)
    assert second['model'] == 'gemini-3.5-flash-lite' and seen == ['gemini-3.8-flash', 'gemini-3.5-flash-lite']


def test_model_override_is_also_restored_when_the_call_falls_back_or_fails(monkeypatch):
    svc = RemoteLLMService.__new__(RemoteLLMService)
    svc.api_keys_manager, svc.active_provider, svc.fallback_chain = None, 'gemini', []
    svc.providers = {'gemini': {'api_key': 'k', 'model': 'gemini-3.5-flash-lite', 'temperature': 0.7, 'max_tokens': 8192}}
    monkeypatch.setattr(RemoteLLMService, '_models_cache', [])

    def boom(self, pid, msgs):
        raise requests.exceptions.HTTPError('500 server error')
    monkeypatch.setattr(RemoteLLMService, '_call_openai_compat', boom)
    out = svc.generate_structured('s', 'u', provider_id='gemini', model='gemini-3.8-flash', max_tokens=8000)
    assert not out['success'] and svc.providers['gemini']['model'] == 'gemini-3.5-flash-lite'


# ── Modèles frères Gemini : même fournisseur, autre quota, avant OpenRouter ──────────────────────────────────

def make_gemini_service(monkeypatch, behaviour, free_models=()):
    """behaviour(provider, model) → texte ou lève ; retourne (service, liste des appels)."""
    calls = []
    svc = RemoteLLMService.__new__(RemoteLLMService)
    svc.api_keys_manager, svc.active_provider, svc.fallback_chain = None, 'gemini', []
    svc.providers = {'gemini': {'api_key': 'k', 'model': 'gemini-3.5-flash-lite', 'temperature': 0.7, 'max_tokens': 8192},
                     'openrouter': {'api_key': 'k', 'model': 'vendor/mid:free', 'temperature': 0.7, 'max_tokens': 8192}}
    monkeypatch.setattr(RemoteLLMService, '_models_cache', list(free_models))
    monkeypatch.setattr(RemoteLLMService, 'fetch_free_models', lambda self: list(free_models))

    def raw(self, provider_id, messages):
        model = self.providers[provider_id]['model']
        calls.append((provider_id, model))
        return behaviour(provider_id, model)
    monkeypatch.setattr(RemoteLLMService, '_call_openai_compat_raw', raw)
    monkeypatch.delenv('GEMINI_FALLBACK_MODELS', raising=False)
    return svc, calls


def quota_then_ok(provider, model):
    if model == 'gemini-3.5-flash-lite':
        raise requests.exceptions.HTTPError('429 quota exceeded per-day')
    return 'REPORT'


def test_quota_exhausted_model_falls_back_to_a_gemini_sibling_before_openrouter(monkeypatch):
    svc, calls = make_gemini_service(monkeypatch, quota_then_ok, [MID])
    out = svc.generate_structured('s', 'u', report_type='economique-strategique', provider_id='gemini', max_tokens=8000)
    assert out['success'] and out['provider'] == 'gemini' and out['model'] == 'gemini-3.1-flash-lite'
    assert out['fallback_from'] == 'gemini' and out['fallback_model'] == 'gemini-3.1-flash-lite'
    assert calls == [('gemini', 'gemini-3.5-flash-lite'), ('gemini', 'gemini-3.1-flash-lite')]      # OpenRouter n'est pas touché
    assert svc.providers['gemini']['model'] == 'gemini-3.5-flash-lite'                              # modèle de base rétabli


def test_siblings_all_failing_still_reach_openrouter(monkeypatch):
    def behaviour(provider, model):
        if provider == 'gemini':
            raise requests.exceptions.HTTPError('429 quota exceeded per-day')
        return 'FROM OPENROUTER'
    svc, calls = make_gemini_service(monkeypatch, behaviour, [MID])
    out = svc.generate_structured('s', 'u', provider_id='gemini', max_tokens=8000)
    assert out['success'] and out['provider'] == 'openrouter'
    assert [p for p, _ in calls] == ['gemini', 'gemini', 'openrouter']


def test_sibling_list_can_be_overridden_and_never_repeats_the_failing_model(monkeypatch):
    svc, calls = make_gemini_service(monkeypatch, quota_then_ok, [])
    monkeypatch.setenv('GEMINI_FALLBACK_MODELS', 'gemini-3.5-flash-lite, gemini-3.8-flash')
    out = svc.generate_structured('s', 'u', provider_id='gemini', max_tokens=8000)
    assert out['model'] == 'gemini-3.8-flash'                                                       # le modèle en échec est sauté
    assert calls == [('gemini', 'gemini-3.5-flash-lite'), ('gemini', 'gemini-3.8-flash')]


def test_a_bad_request_is_not_retried_on_a_sibling(monkeypatch):
    def behaviour(provider, model):
        raise requests.exceptions.HTTPError('400 invalid argument')
    svc, calls = make_gemini_service(monkeypatch, behaviour, [])
    out = svc.generate_structured('s', 'u', provider_id='gemini', max_tokens=8000)
    assert not out['success'] and [c for c in calls if c[0] == 'gemini'] == [('gemini', 'gemini-3.5-flash-lite')]   # pas de modèle frère


def test_overloaded_model_503_also_tries_the_sibling(monkeypatch):
    def behaviour(provider, model):
        if model == 'gemini-3.5-flash-lite':
            raise requests.exceptions.HTTPError('503 model overloaded')
        return 'OK'
    svc, calls = make_gemini_service(monkeypatch, behaviour, [])
    assert svc.generate_structured('s', 'u', provider_id='gemini', max_tokens=8000)['model'] == 'gemini-3.1-flash-lite'


def test_explicit_model_that_fails_falls_back_to_siblings_and_is_restored(monkeypatch):
    def behaviour(provider, model):
        if model == 'gemini-3.8-flash':
            raise requests.exceptions.HTTPError('429 quota exceeded per-day')
        return 'OK'
    svc, calls = make_gemini_service(monkeypatch, behaviour, [])
    out = svc.generate_structured('s', 'u', provider_id='gemini', model='gemini-3.8-flash', max_tokens=8000)
    assert out['success'] and out['model'] == 'gemini-3.1-flash-lite'
    assert svc.providers['gemini']['model'] == 'gemini-3.5-flash-lite'
