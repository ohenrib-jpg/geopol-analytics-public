"""Fixtures réelles (extraits des flux ouverts du 7 octobre 2026) et faux réseau des tests du module Relations."""

import json
import os

import requests

FIXTURES = os.path.join(os.path.dirname(__file__), 'fixtures')


def path(name):
    return os.path.join(FIXTURES, name)


def load_json(name):
    with open(path(name), encoding='utf-8') as fh:
        return json.load(fh)


def load_bytes(name):
    with open(path(name), 'rb') as fh:
        return fh.read()


class FakeResponse:
    def __init__(self, payload=None, content=None, status=200):
        self.payload, self.content, self.status_code = payload, content, status

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(f'HTTP {self.status_code}')

    def json(self):
        return self.payload


class FakeSession:
    """`handler(url, params)` rend la charge utile JSON, des octets, une exception à lever ou une FakeResponse."""

    def __init__(self, handler):
        self.handler, self.calls, self.headers = handler, [], {}

    def get(self, url, params=None, timeout=None):
        self.calls.append((url, params))
        out = self.handler(url, params)
        if isinstance(out, Exception):
            raise out
        if isinstance(out, FakeResponse):
            return out
        if isinstance(out, (bytes, bytearray)):
            return FakeResponse(content=bytes(out))
        return FakeResponse(payload=out, content=json.dumps(out).encode())
