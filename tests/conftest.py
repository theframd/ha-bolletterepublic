"""Fake di aiohttp.ClientSession che serve le fixture JSON del contratto.

Registra le richieste per poter verificare query string e header
(updated_after, after, cursor, If-None-Match, Authorization).
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional
from urllib.parse import urlparse

import pytest

REPO_ROOT = Path(__file__).parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

FIXTURES = Path(__file__).parent / "fixtures"

BASE_URL = "https://cassetto.bollettepublic.it/api/home-automation/v1"


def load_fixture(name: str) -> Any:
    return json.loads((FIXTURES / name).read_text())


class FakeResponse:
    def __init__(self, status: int, payload: Any = None, headers: Optional[Dict[str, str]] = None):
        self.status = status
        self._payload = payload
        self.headers = headers or {}

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def json(self):
        if self._payload is None:
            raise ValueError("no body")
        return self._payload

    async def text(self):
        return json.dumps(self._payload) if self._payload is not None else ""


class FakeSession:
    """Sostituisce aiohttp.ClientSession nei test.

    `routes` associa un path relativo (es. "/utenze") a:
      - una stringa: nome fixture JSON da servire con 200
      - una tupla (status, payload, headers): risposta custom (es. errore)
      - una callable(params, headers) -> FakeResponse: routing dinamico
    """

    def __init__(self, routes: Dict[str, Any]):
        self.routes = routes
        self.requests: List[Dict[str, Any]] = []

    def get(self, url: str, headers: Optional[Dict[str, str]] = None, params: Optional[Dict[str, Any]] = None):
        path = urlparse(url).path.replace("/api/home-automation/v1", "", 1)
        self.requests.append({"path": path, "params": dict(params or {}), "headers": dict(headers or {})})
        handler = self.routes[path]
        if callable(handler):
            return handler(params or {}, headers or {})
        if isinstance(handler, tuple):
            status, payload, hdrs = handler
            return FakeResponse(status, payload, hdrs)
        return FakeResponse(200, load_fixture(handler), {"X-RateLimit-Remaining": "57"})


@pytest.fixture
def make_client():
    from custom_components.bolletterepublic.pyportale import PyPortaleClient

    def _make(routes: Dict[str, Any], token: str = "token-di-test"):
        session = FakeSession(routes)
        return PyPortaleClient(session, token, base_url=BASE_URL), session

    return _make
