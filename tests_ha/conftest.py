"""Test di integrazione reali con pytest-homeassistant-custom-component.

Eseguiti con il venv Python 3.13 (HA 2026.2.3), separati dalla suite logica
(py3.9) in tests/.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

pytest_plugins = "pytest_homeassistant_custom_component"

FIXTURES = Path(__file__).parent.parent / "tests" / "fixtures"


def load_fixture(name: str):
    return json.loads((FIXTURES / name).read_text())


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    yield


@pytest.fixture
def mock_api(aioclient_mock):
    """Mock di tutti gli endpoint del contratto via aioclient_mock."""
    from custom_components.bolletterepublic.pyportale import BASE_URL

    base = BASE_URL
    aioclient_mock.get(f"{base}/me", json=load_fixture("me.json"))
    aioclient_mock.get(f"{base}/utenze", json=load_fixture("utenze.json"))
    for u in ("IT001E00000000", "IT0000000000000"):
        aioclient_mock.get(
            f"{base}/utenze/{u}/letture/latest", json=load_fixture("letture_latest.json")
        )
        aioclient_mock.get(
            f"{base}/utenze/{u}/letture",
            json=load_fixture("letture_hourly.json"),
        )
        aioclient_mock.get(
            f"{base}/utenze/{u}/letture",
            json=load_fixture("letture_daily.json"),
            params={"granularity": "daily"},
        )
        aioclient_mock.get(f"{base}/utenze/{u}/spese", json=load_fixture("spese.json"))
        aioclient_mock.get(
            f"{base}/utenze/{u}/prezzi", json=load_fixture("prezzi_monoraria.json")
        )
        aioclient_mock.get(
            f"{base}/utenze/{u}/costi-fissi", json=load_fixture("costi_fissi.json")
        )
    aioclient_mock.get(f"{base}/eventi", json=load_fixture("eventi.json"))
    return aioclient_mock


@pytest.fixture
def recorder_db_url(pytestconfig, tmp_path_factory):
    """Override: db sqlite su disco senza assert sull'ordine dei fixture."""
    return f"sqlite:///{tmp_path_factory.mktemp('recdb')}/recorder.db"
