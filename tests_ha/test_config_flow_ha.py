"""Test HA reali (PHACC): config flow completo contro le fixture del contratto."""
from __future__ import annotations

from homeassistant.config_entries import SOURCE_USER
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType

from custom_components.bolletterepublic.const import CONF_TOKEN, CONF_UTENZE, DOMAIN
from custom_components.bolletterepublic.pyportale import BASE_URL

from conftest import load_fixture

UTENZA_LUCE = "IT001E00000000"
UTENZA_GAS = "IT0000000000000"


async def test_flow_token_invalido(hass: HomeAssistant, aioclient_mock):
    aioclient_mock.get(
        f"{BASE_URL}/me",
        status=401,
        json={
            "type": "https://cassetto.bolletterepublic.it/problems/token-invalid",
            "title": "token-invalid",
            "status": 401,
            "detail": "Token non valido",
        },
    )
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    assert result["type"] == FlowResultType.FORM
    assert result["step_id"] == "user"

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_TOKEN: "token-sbagliato"}
    )
    assert result["type"] == FlowResultType.FORM
    assert result["errors"] == {"base": "invalid_auth"}


async def test_flow_completo_due_utenze_due_entry(hass: HomeAssistant, mock_api):
    """DoD Fase 2 end-to-end: token valido -> sélection -> 2 entry e 2 device."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_TOKEN: "token-valido"}
    )
    assert result["type"] == FlowResultType.FORM
    assert result["step_id"] == "utenze"

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_UTENZE: [UTENZA_LUCE, UTENZA_GAS]}
    )
    assert result["type"] == FlowResultType.FORM
    assert result["step_id"] == "import_storico"  # chiede quanti giorni importare
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"giorni": 365}
    )
    assert result["type"] == FlowResultType.CREATE_ENTRY

    entries = hass.config_entries.async_entries(DOMAIN)
    assert len(entries) == 2
    ids = {e.data["utenza_id"] for e in entries}
    assert ids == {UTENZA_LUCE, UTENZA_GAS}
    for e in entries:
        assert e.unique_id.startswith("u-8f2a:")
        assert e.data[CONF_TOKEN] == "token-valido"


async def test_404_utenza_non_trovata_disabilita_entry(hass: HomeAssistant, aioclient_mock):
    """DoD Fase 2: 404 utenza-non-trovata -> entry disabilitata."""
    from custom_components.bolletterepublic.pyportale import BASE_URL

    aioclient_mock.get(f"{BASE_URL}/me", json=load_fixture("me.json"))
    aioclient_mock.get(f"{BASE_URL}/utenze", json=load_fixture("utenze.json"))
    aioclient_mock.get(
        f"{BASE_URL}/utenze/{UTENZA_LUCE}/letture/latest",
        status=404,
        json={
            "type": "https://cassetto.bolletterepublic.it/problems/utenza-non-trovata",
            "title": "utenza-non-trovata",
            "status": 404,
            "detail": "Utenza non trovata",
        },
    )
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_TOKEN: "token-valido"}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_UTENZE: [UTENZA_LUCE]}
    )
    await hass.config_entries.flow.async_configure(result["flow_id"], {"giorni": 30})
    await hass.async_block_till_done()

    entry = hass.config_entries.async_entries(DOMAIN)[0]
    assert entry.disabled_by is not None  # disabilitata su 404


async def test_401_avvia_reauth(hass: HomeAssistant, aioclient_mock):
    """DoD Fase 2: 401 token-invalid -> flusso di re-auth avviato."""
    from homeassistant.config_entries import SOURCE_REAUTH
    from custom_components.bolletterepublic.pyportale import BASE_URL

    aioclient_mock.get(f"{BASE_URL}/me", json=load_fixture("me.json"))
    aioclient_mock.get(f"{BASE_URL}/utenze", json=load_fixture("utenze.json"))
    aioclient_mock.get(
        f"{BASE_URL}/utenze/{UTENZA_LUCE}/letture/latest",
        status=401,
        json={
            "type": "https://cassetto.bolletterepublic.it/problems/token-invalid",
            "title": "token-invalid",
            "status": 401,
            "detail": "Token revocato",
        },
    )
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_TOKEN: "token-valido"}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_UTENZE: [UTENZA_LUCE]}
    )
    await hass.config_entries.flow.async_configure(result["flow_id"], {"giorni": 30})
    await hass.async_block_till_done()

    flussi = hass.config_entries.flow.async_progress_by_handler(DOMAIN)
    assert any(f["context"].get("source") == SOURCE_REAUTH for f in flussi)
