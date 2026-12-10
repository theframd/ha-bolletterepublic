"""Test Fase 2: logica del config flow (senza pacchetto homeassistant).

DoD Fase 2: un account con 2 utenze produce 2 entry e 2 device; token
revocato -> flusso di re-auth; 404 utenza-non-trovata -> entry disabilitata.
"""
from __future__ import annotations

import pytest

from custom_components.bolletterepublic.pyportale import ApiError, AuthError, UtenzaNotFoundError
from conftest import FakeResponse, load_fixture

from custom_components.bolletterepublic.const import (
    CONF_TOKEN,
    CONF_UTENZA_ID,
    CONF_UTENTE_ID,
)
from custom_components.bolletterepublic.flow_logic import (
    build_entries,
    check_utenza_exists,
    entry_title,
    entry_unique_id,
    utenza_label,
    validate_token,
)

UTENZA_LUCE = "IT001E00000000"
UTENZA_GAS = "IT0000000000000"

ROUTES = {
    "/me": "me.json",
    "/utenze": "utenze.json",
    f"/utenze/{UTENZA_LUCE}/letture/latest": "letture_latest.json",
    f"/utenze/{UTENZA_GAS}/letture/latest": "letture_latest.json",
}


async def test_validate_token_ok(make_client):
    _, session = make_client(ROUTES)
    result = await validate_token(session, "token-di-test")
    assert result.profilo.utente_id == "u-8f2a"
    assert len(result.utenze) == 2


async def test_validate_token_invalido_solleva_auth_error(make_client):
    routes = {"/me": (401, {"type": "https://x/problems/token-invalid", "detail": "no"}, {})}
    _, session = make_client(routes)
    with pytest.raises(AuthError):
        await validate_token(session, "token-revocato")


async def test_validate_token_rete_giu_solleva_api_error(make_client):
    routes = {"/me": (503, {"type": "https://x/problems/service-unavailable"}, {})}
    _, session = make_client(routes)
    with pytest.raises(ApiError):
        await validate_token(session, "token-di-test")


async def test_account_2_utenze_produce_2_entry(make_client):
    """DoD: selezione di entrambe le utenze -> 2 entry con unique_id distinti."""
    _, session = make_client(ROUTES)
    result = await validate_token(session, "token-di-test")
    entries = build_entries(result.profilo, result.utenze, "token-di-test")

    assert len(entries) == 2
    luce, gas = entries
    assert luce["unique_id"] == f"u-8f2a:{UTENZA_LUCE}"
    assert gas["unique_id"] == f"u-8f2a:{UTENZA_GAS}"
    assert luce["unique_id"] != gas["unique_id"]

    assert luce["data"][CONF_TOKEN] == "token-di-test"
    assert luce["data"][CONF_UTENTE_ID] == "u-8f2a"
    assert luce["data"][CONF_UTENZA_ID] == UTENZA_LUCE
    assert gas["data"][CONF_UTENZA_ID] == UTENZA_GAS

    assert UTENZA_LUCE in luce["title"]
    assert UTENZA_GAS in gas["title"]


async def test_selezione_singola_utenza(make_client):
    _, session = make_client(ROUTES)
    result = await validate_token(session, "token-di-test")
    solo_gas = [u for u in result.utenze if u.is_gas]
    entries = build_entries(result.profilo, solo_gas, "token-di-test")
    assert len(entries) == 1
    assert entries[0]["data"][CONF_UTENZA_ID] == UTENZA_GAS


async def test_label_utenze_per_checkbox(make_client):
    _, session = make_client(ROUTES)
    result = await validate_token(session, "token-di-test")
    labels = {u.id: utenza_label(u) for u in result.utenze}
    assert "IT001E00000000" in labels[UTENZA_LUCE]
    assert "Enel Energia" in labels[UTENZA_LUCE]
    assert "IT0000000000000" in labels[UTENZA_GAS]
    assert "Smc" in labels[UTENZA_GAS]


async def test_reauth_token_nuovo_valido(make_client):
    """DoD: token revocato -> re-auth con token nuovo che valida di nuovo."""
    _, session = make_client(ROUTES)
    result = await validate_token(session, "token-nuovo")
    assert result.profilo.utente_id == "u-8f2a"
    # la entry aggiornata mantiene utenza_id, cambia solo il token
    entries = build_entries(result.profilo, result.utenze, "token-nuovo")
    assert entries[0]["data"][CONF_TOKEN] == "token-nuovo"
    assert entries[0]["unique_id"] == f"u-8f2a:{UTENZA_LUCE}"


async def test_check_utenza_404_solleva_utenza_not_found(make_client):
    """DoD: 404 utenza-non-trovata -> UtenzaNotFoundError (entry disabilitata)."""
    routes = {
        f"/utenze/{UTENZA_LUCE}/letture/latest": (
            404,
            {"type": "https://x/problems/utenza-non-trovata", "detail": "gone"},
            {},
        )
    }
    _, session = make_client(routes)
    with pytest.raises(UtenzaNotFoundError):
        await check_utenza_exists(session, "token-di-test", UTENZA_LUCE)


async def test_check_utenza_401_solleva_auth_error(make_client):
    """DoD: 401 -> AuthError (parte il flusso di re-auth)."""
    routes = {
        f"/utenze/{UTENZA_LUCE}/letture/latest": (
            401,
            {"type": "https://x/problems/token-invalid", "detail": "no"},
            {},
        )
    }
    _, session = make_client(routes)
    with pytest.raises(AuthError):
        await check_utenza_exists(session, "token-revocato", UTENZA_LUCE)


async def test_check_utenza_ok(make_client):
    _, session = make_client(ROUTES)
    # nessuna eccezione: utenza esistente
    await check_utenza_exists(session, "token-di-test", UTENZA_LUCE)


def test_entry_unique_id_e_title():
    assert entry_unique_id("u-8f2a", UTENZA_LUCE) == f"u-8f2a:{UTENZA_LUCE}"


def test_device_name_per_tipo_utenza(make_client=None):
    """Device nominati 'Elettricità <POD>' / 'Gas <PDR>'."""
    from custom_components.bolletterepublic.flow_logic import device_name
    from custom_components.bolletterepublic.pyportale.models import Utenza

    luce = Utenza(id="IT001E00000000", tipo="elettrica", operatore="Enel",
                  pod="IT001E00000000", unita="kWh")
    gas = Utenza(id="00881110831417", tipo="gas", operatore="Yada",
                 pdr="00881110831417", unita="Smc", coefficiente_conversione_kwh=10.69)
    assert device_name(luce) == "Elettricità IT001E00000000"
    assert device_name(gas) == "Gas 00881110831417"
