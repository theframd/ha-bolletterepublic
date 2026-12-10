"""Test HA reali (PHACC): setup entry -> device + sensori + eventi HA."""
from __future__ import annotations

from unittest.mock import AsyncMock, patch

from homeassistant.config_entries import SOURCE_USER
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import device_registry as dr, entity_registry as er

from custom_components.bolletterepublic.const import CONF_TOKEN, CONF_UTENZE, DOMAIN
from custom_components.bolletterepublic.pyportale.models import (
    CostiFissi,
    Evento,
    LetturaGiornaliera,
    Page,
    Prezzi,
    SerieSpese,
    SpesaMese,
    Utenza,
    UltimaLettura,
    VoceCosto,
)

from conftest import load_fixture

UTENZA_LUCE = "IT001E00000000"


async def _flow_entra(hass: HomeAssistant, mock_api) -> None:
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_TOKEN: "token-valido"}
    )
    await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_UTENZE: [UTENZA_LUCE]}
    )


def _patch_client():
    """Sostituisce i metodi del client con dati dalle fixture."""
    eventi = Page(
        items=[], next_cursor=None
    )  # letture/eventi: genug, i sensori leggono quel che c'e'
    return [
        patch(
            f"custom_components.bolletterepublic.pyportale.client.PyPortaleClient.get_utenze",
            AsyncMock(
                return_value=[
                    Utenza(
                        id=UTENZA_LUCE, tipo="elettrica", operatore="Enel Energia",
                        pod=UTENZA_LUCE, tipo_misura="giornaliera", unita="kWh",
                        aggiornato_al="2026-12-04T15:02:01+01:00",
                    )
                ]
            ),
        ),
        patch(
            "custom_components.bolletterepublic.pyportale.client.PyPortaleClient.get_ultima_lettura",
            AsyncMock(
                return_value=UltimaLettura(
                    ora="2026-11-30T14:00:00+01:00", valore=0.651, fascia="F1"
                )
            ),
        ),
        patch(
            "custom_components.bolletterepublic.pyportale.client.PyPortaleClient.get_letture",
            AsyncMock(
                side_effect=lambda utenza_id, granularity="hourly", **kw: Page(
                    items=(
                        [LetturaGiornaliera(giorno="2026-11-01", valore=9.74)]
                        if granularity == "daily"
                        else []
                    ),
                    next_cursor=None,
                )
            ),
        ),
        patch(
            "custom_components.bolletterepublic.pyportale.client.PyPortaleClient.get_eventi",
            AsyncMock(
                return_value=Page(
                    items=[
                        Evento(
                            id="b3f9a2c1-0000-4000-8000-000000000001",
                            tipo="risparmio_trovato",
                            created_at="2026-12-03T09:10:00+01:00",
                            utenza_id=UTENZA_LUCE,
                            dati={
                                "valore_risparmio_annuo": 184.50,
                                "valore_risparmio_mensile": 15.38,
                                "operatore_proposto": "NeN",
                                "validita_offerta": "2026-12-31",
                            },
                        )
                    ],
                    next_cursor=None,
                )
            ),
        ),
        patch(
            "custom_components.bolletterepublic.pyportale.client.PyPortaleClient.get_spese",
            AsyncMock(
                return_value=SerieSpese(
                    valuta="EUR",
                    mesi=[
                        SpesaMese(
                            mese=__import__("datetime").date.today().strftime("%Y-%m"),
                            spesa_totale=61.20,
                            in_corso=True,
                        )
                    ],
                )
            ),
        ),
        patch(
            "custom_components.bolletterepublic.pyportale.client.PyPortaleClient.get_prezzi",
            AsyncMock(
                return_value=Prezzi(
                    mese="2026-11",
                    unita_misura="EUR/kWh",
                    tipo_tariffa="monoraria",
                    prezzi={"monoraria": 0.1423},
                )
            ),
        ),
        patch(
            "custom_components.bolletterepublic.pyportale.client.PyPortaleClient.get_costi_fissi",
            AsyncMock(
                return_value=CostiFissi(
                    mese="2026-11",
                    totale_mensile=22.30,
                    voci=[VoceCosto(descrizione="Trasporto", importo=12.80)],
                )
            ),
        ),
    ]


async def test_setup_entry_crea_device_e_sensor(mock_recorder_before_hass, hass: HomeAssistant, mock_api):
    """DoD: entry configurata -> setup OK -> device + entità presenti."""
    patches = _patch_client()
    for p in patches:
        p.start()
    try:
        await _flow_entra(hass, mock_api)
        entry = hass.config_entries.async_entries(DOMAIN)[0]
        await hass.async_block_till_done()
    finally:
        for p in patches:
            p.stop()

    assert entry.state.name == "LOADED"

    dev_reg = dr.async_get(hass)
    device = dev_reg.async_get_device(identifiers={(DOMAIN, UTENZA_LUCE)})
    assert device is not None
    assert device.manufacturer == "BolletteRepublic"

    ent_reg = er.async_get(hass)
    sensori = [
        e for e in er.async_entries_for_config_entry(ent_reg, entry.entry_id)
        if e.domain == "sensor"
    ]
    assert len(sensori) >= 3  # consumo_totale, consumo_oggi, ultima_lettura, ...


async def test_stati_entita_non_unknown(mock_recorder_before_hass, hass: HomeAssistant, mock_api):
    """Gli stati dei sensori devono essere valorizzati (non 'unknown')."""
    patches = _patch_client()
    for p in patches:
        p.start()
    try:
        await _flow_entra(hass, mock_api)
        await hass.async_block_till_done()
    finally:
        for p in patches:
            p.stop()

    entry = hass.config_entries.async_entries(DOMAIN)[0]
    ent_reg = er.async_get(hass)
    for e in er.async_entries_for_config_entry(ent_reg, entry.entry_id):
        state = hass.states.get(e.entity_id)
        print(e.entity_id, "->", state.state if state else "NO STATE")
        assert state is not None, f"{e.entity_id} senza stato"
        assert state.state not in ("unknown", "unavailable"), f"{e.entity_id} = {state.state}"
