"""Ollama Cloud (chantier LLM, lot 4, 15 octobre 2026) : `qwen3.5`, écrit en dur dans le démon DS_Agent et dans la chaîne des rapports,
a été retiré du catalogue (« 410 Gone » à chaque appel). Le modèle se règle par OLLAMA_CLOUD_MODEL ; chaque appel est compté avec sa cause."""

import importlib.util
import sys
import types
from pathlib import Path

import pytest
import requests

from Flask.services import llm_routes as lr
from Flask.services import llm_usage as lu
from Flask.services import ollama_cloud as oc
from Flask.services.remote_llm_service import RemoteLLMService
from Flask.modules.ia.tests.test_llm_routes import FakeRedis, counts   # noqa: F401  (fixtures et assistants partagés)


@pytest.fixture
def redis(monkeypatch):
    r = FakeRedis()
    monkeypatch.setattr(lu, '_redis', lambda: r)
    return r


class FakeResponse:
    def __init__(self, status=200, payload=None, text=''):
        self.status_code, self._payload, self.text = status, payload, text

    def json(self):
        if self._payload is None:
            raise ValueError('pas de JSON')
        return self._payload


def answer(content='[FR] Quatre phrases. [EN] Four sentences.', reasoning='', finish='stop'):
    message = {'role': 'assistant', 'content': content}
    if reasoning:
        message['reasoning'] = reasoning
    return {'choices': [{'message': message, 'finish_reason': finish}]}


def capture(monkeypatch, response):
    seen = {}

    def post(url, json=None, headers=None, timeout=None):
        seen.update(url=url, json=json, headers=headers, timeout=timeout)
        return response
    monkeypatch.setattr(requests, 'post', post)
    return seen


def test_the_default_model_is_one_the_account_serves_and_can_be_changed(monkeypatch):
    monkeypatch.delenv('OLLAMA_CLOUD_MODEL', raising=False)
    assert oc.model() == 'gpt-oss:120b' and oc.model() != 'qwen3.5'
    monkeypatch.setenv('OLLAMA_CLOUD_MODEL', ' nemotron-3-super ')
    assert oc.model() == 'nemotron-3-super'


def test_chat_sends_an_openai_request_and_counts_the_call(redis, monkeypatch):
    monkeypatch.delenv('OLLAMA_CLOUD_MODEL', raising=False)
    seen = capture(monkeypatch, FakeResponse(200, answer()))
    text = oc.chat('Tu es EMMA.', 'Brief ?', max_tokens=900, origin='ds_agent_brief', api_key='cle-secrete')
    assert text.startswith('[FR]')
    assert seen['url'] == 'https://ollama.com/v1/chat/completions' and seen['headers']['Authorization'] == 'Bearer cle-secrete'
    body = seen['json']
    assert body['model'] == 'gpt-oss:120b' and body['max_tokens'] == 900 and body['stream'] is False
    assert [m['role'] for m in body['messages']] == ['system', 'user']
    assert counts(redis) == {'ollama_cloud|gpt-oss:120b|ds_agent_brief|ok': 1}


def test_a_retired_model_is_counted_as_a_client_error_and_raises(redis, monkeypatch):
    capture(monkeypatch, FakeResponse(410, {'error': {'message': 'model qwen3.5 is no longer available'}}))
    with pytest.raises(oc.OllamaCloudError) as err:
        oc.chat('s', 'u', model_id='qwen3.5', api_key='k', origin='ds_agent_brief')
    assert err.value.status == 410 and 'no longer available' in str(err.value)
    assert counts(redis) == {'ollama_cloud|qwen3.5|ds_agent_brief|client_error': 1}


def test_reasoning_alone_is_an_empty_answer_never_returned_as_text(redis, monkeypatch):
    """Un modèle à raisonnement peut épuiser max_tokens avant d'écrire : la réflexion n'est pas la réponse."""
    capture(monkeypatch, FakeResponse(200, answer(content='', reasoning='Let me think… ' * 50, finish='length')))
    with pytest.raises(oc.OllamaCloudError) as err:
        oc.chat('s', 'u', api_key='k', origin='ds_agent_brief')
    assert 'réponse vide (length' in str(err.value) and 'réflexion' in str(err.value)
    assert list(counts(redis)) == ['ollama_cloud|gpt-oss:120b|ds_agent_brief|empty']
    capture(monkeypatch, FakeResponse(200, answer(content='<think>raisonnement</think>[FR] Réponse. [EN] Answer.')))
    assert oc.chat('s', 'u', api_key='k') == '[FR] Réponse. [EN] Answer.'                 # un bloc <think> resté dans le texte est retiré


def test_timeouts_server_errors_and_a_missing_key_are_counted_by_cause(redis, monkeypatch):
    def timeout(*a, **k):
        raise requests.exceptions.ReadTimeout('Read timed out. (read timeout=45)')
    monkeypatch.setattr(requests, 'post', timeout)
    with pytest.raises(requests.exceptions.Timeout):
        oc.chat('s', 'u', api_key='k', origin='x')
    capture(monkeypatch, FakeResponse(503, text='overloaded'))
    with pytest.raises(oc.OllamaCloudError):
        oc.chat('s', 'u', api_key='k', origin='x')
    monkeypatch.delenv('OLLAMA_CLOUD_API_KEY', raising=False)
    with pytest.raises(oc.OllamaCloudError) as err:
        oc.chat('s', 'u')                                                # sans clé : aucun appel ne part, rien n'est compté
    assert err.value.status == 401
    assert counts(redis) == {'ollama_cloud|gpt-oss:120b|x|timeout': 1, 'ollama_cloud|gpt-oss:120b|x|server_error': 1}


def test_the_probe_reports_each_candidate_without_stopping_at_the_first_failure(redis, monkeypatch):
    def post(url, json=None, headers=None, timeout=None):
        mdl = json['model']
        if mdl == 'qwen3.5':
            return FakeResponse(410, {'error': {'message': 'gone'}})
        if mdl == 'gpt-oss:20b':
            return FakeResponse(200, answer(content='trop court sans les deux langues'))
        return FakeResponse(200, answer())
    monkeypatch.setattr(requests, 'post', post)
    monkeypatch.setenv('OLLAMA_CLOUD_API_KEY', 'k')
    out = oc.probe(['gpt-oss:120b', 'qwen3.5', 'gpt-oss:20b'])
    lines = out.split('\n')
    assert lines[0].startswith('  OK') and 'FR+EN oui' in lines[0]
    assert lines[1].startswith('  ÉCHEC') and 'client_error' in lines[1] and '410' in lines[1]
    assert lines[2].startswith('  OK') and 'FR+EN NON' in lines[2]
    assert set(counts(redis)) == {'ollama_cloud|gpt-oss:120b|probe|ok', 'ollama_cloud|qwen3.5|probe|client_error',
                                  'ollama_cloud|gpt-oss:20b|probe|ok'}


def test_cli_prints_the_configured_model_and_never_the_key(monkeypatch, capsys):
    monkeypatch.delenv('OLLAMA_CLOUD_MODEL', raising=False)
    monkeypatch.setenv('OLLAMA_CLOUD_API_KEY', 'cle-secrete-xyz')
    assert oc._main(['--env', '/nonexistent']) == 0
    assert 'Modèle configuré : gpt-oss:120b (défaut' in capsys.readouterr().out
    monkeypatch.delenv('OLLAMA_CLOUD_API_KEY')
    assert oc._main(['--probe', '--env', '/nonexistent']) == 1
    assert 'cle-secrete' not in capsys.readouterr().out


def test_the_report_chain_uses_the_configured_model_and_knows_its_context_window(monkeypatch):
    monkeypatch.setenv('OLLAMA_CLOUD_API_KEY', 'k')
    monkeypatch.delenv('OLLAMA_CLOUD_MODEL', raising=False)
    spec = RemoteLLMService.SUPPORTED_PROVIDERS['ollama_cloud']
    assert spec['default_model'] == oc.DEFAULT_MODEL and 'qwen3.5' not in spec['models'] and oc.DEFAULT_MODEL in spec['models']
    assert RemoteLLMService._KNOWN_CONTEXT_LENGTHS[oc.DEFAULT_MODEL] >= 100_000
    svc = RemoteLLMService.__new__(RemoteLLMService)
    svc.providers = {}
    svc.api_keys_manager = None
    assert svc._init_provider('ollama_cloud') and svc.providers['ollama_cloud']['model'] == 'gpt-oss:120b'
    monkeypatch.setenv('OLLAMA_CLOUD_MODEL', 'nemotron-3-super')
    assert svc._init_provider('ollama_cloud') and svc.providers['ollama_cloud']['model'] == 'nemotron-3-super'


# ── Démon DS_Agent : Ollama Cloud passe par le module, OpenRouter par un modèle nommé ─────────────────────────────

@pytest.fixture
def daemon(monkeypatch):
    from unittest.mock import MagicMock
    monkeypatch.setattr(sys, 'path', list(sys.path))
    for name in ('omega_bridge', 'rag_bridge', 'indicators_client', 'cross_analyzer', 'emergent_detector', 'alert_dispatcher',
                 'omega_reporter'):
        monkeypatch.setitem(sys.modules, name, MagicMock())
    built = []

    class FakeClient:
        def __init__(self, provider=None, model=None):
            self.provider, self.model, self.api_key = provider, model, 'k'
            built.append((provider, model))

        def generate(self, system, user, **kw):
            return ''
    monkeypatch.setitem(sys.modules, 'llm_client', types.SimpleNamespace(LLMClient=FakeClient))
    path = Path(__file__).resolve().parents[4] / 'DS_Agent' / 'daemon_analyzer.py'
    spec = importlib.util.spec_from_file_location('ds_agent_daemon_ollama_test', path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    mod.built_clients = built
    return mod


def fail_gemini(monkeypatch):
    def fail(origin, prompt, **kw):
        raise lr.LLMRouteError('tous en panne')
    monkeypatch.setattr(lr, 'gemini_generate', fail)


def test_the_daemon_asks_ollama_cloud_for_the_configured_model_and_uses_its_answer(daemon, redis, monkeypatch):
    fail_gemini(monkeypatch)
    monkeypatch.setenv('OLLAMA_CLOUD_API_KEY', 'k')
    monkeypatch.setenv('OLLAMA_CLOUD_MODEL', 'nemotron-3-super')
    monkeypatch.delenv('DISABLE_LOCAL_LLM', raising=False)
    seen = capture(monkeypatch, FakeResponse(200, answer('[FR] Brief Ollama, quatre phrases. [EN] Ollama brief, four sentences.')))
    brief = daemon.DaemonAnalyzer.__new__(daemon.DaemonAnalyzer)._generate_llm_brief({'direction': 'STABLE'}, {}, [], [])
    assert brief.startswith('[FR] Brief Ollama')
    assert seen['url'].startswith('https://ollama.com/v1') and seen['json']['model'] == 'nemotron-3-super'
    assert seen['json']['max_tokens'] == 1200                            # de la marge pour un modèle qui raisonne avant d'écrire
    assert counts(redis) == {'ollama_cloud|nemotron-3-super|ds_agent_brief|ok': 1}


def test_a_retired_ollama_model_falls_through_to_the_local_model_and_is_counted(daemon, redis, monkeypatch):
    fail_gemini(monkeypatch)
    monkeypatch.setenv('OLLAMA_CLOUD_API_KEY', 'k')
    monkeypatch.delenv('DISABLE_LOCAL_LLM', raising=False)
    urls = []

    def post(url, json=None, headers=None, timeout=None, **kw):
        urls.append(url)
        if 'ollama.com' in url:
            return FakeResponse(410, {'error': {'message': 'gone'}})
        return types.SimpleNamespace(raise_for_status=lambda: None,
                                     json=lambda: {'content': '[FR] Brief local de secours, quatre phrases. [EN] Local brief, four.'})
    monkeypatch.setattr(requests, 'post', post)
    brief = daemon.DaemonAnalyzer.__new__(daemon.DaemonAnalyzer)._generate_llm_brief({'direction': 'STABLE'}, {}, [], [])
    assert brief.startswith('[FR] Brief local') and [u for u in urls if 'ollama.com' in u] and 'localhost' in urls[-1]
    assert counts(redis) == {'ollama_cloud|gpt-oss:120b|ds_agent_brief|client_error': 1}


def test_the_daemon_names_a_free_openrouter_model_other_than_the_gemma_one_it_just_tried(daemon, monkeypatch):
    fail_gemini(monkeypatch)
    monkeypatch.delenv('OLLAMA_CLOUD_API_KEY', raising=False)
    monkeypatch.setenv('DISABLE_LOCAL_LLM', 'true')
    monkeypatch.delenv('DS_AGENT_OPENROUTER_MODEL', raising=False)
    daemon.DaemonAnalyzer.__new__(daemon.DaemonAnalyzer)._generate_llm_brief({'direction': 'STABLE'}, {}, [], [])
    assert daemon.built_clients == [('openrouter', 'nvidia/nemotron-3-super-120b-a12b:free')]
    assert 'gemma' not in daemon.OPENROUTER_BRIEF_MODEL
    daemon.built_clients.clear()
    monkeypatch.setenv('DS_AGENT_OPENROUTER_MODEL', 'autre/modele:free')
    daemon.DaemonAnalyzer.__new__(daemon.DaemonAnalyzer)._generate_llm_brief({'direction': 'STABLE'}, {}, [], [])
    assert daemon.built_clients == [('openrouter', 'autre/modele:free')]
