"""Test HA reali (PHACC): setup entry -> device + sensori + eventi HA."""
from __future__ import annotations

import pytest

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
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_UTENZE: [UTENZA_LUCE]}
    )
    assert result["step_id"] == "import_storico"
    await hass.config_entries.flow.async_configure(result["flow_id"], {"giorni": 30})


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


async def test_import_storico_scrive_statistiche(mock_recorder_before_hass, hass: HomeAssistant, mock_api):
    """DoD: import_storico scarica il passato e scrive nelle statistiche con date originali."""
    from unittest.mock import AsyncMock, patch as _patch
    from conftest import load_fixture
    from custom_components.bolletterepublic.import_service import async_import_storico
    from custom_components.bolletterepublic.data_logic import statistic_id
    from custom_components.bolletterepublic.pyportale.models import LetturaMensile

    monthly = [
        LetturaMensile(mese=m["mese"], valore=m["valore"], fasce=m.get("fasce", {}))
        for m in load_fixture("letture_monthly.json")["letture"]
    ]
    patches = _patch_client()
    patches.append(
        _patch(
            "custom_components.bolletterepublic.pyportale.client.PyPortaleClient.get_utenze",
            AsyncMock(
                return_value=[
                    Utenza(
                        id=UTENZA_LUCE, tipo="elettrica", operatore="Enel Energia",
                        pod=UTENZA_LUCE, tipo_misura="mensile", unita="kWh",
                        aggiornato_al="2026-12-04T15:02:01+01:00",
                    )
                ]
            ),
        )
    )
    patches.append(
        _patch(
            "custom_components.bolletterepublic.pyportale.client.PyPortaleClient.get_letture",
            AsyncMock(return_value=Page(items=monthly, next_cursor=None)),
        )
    )
    stats_mock = AsyncMock(return_value=None)
    patches.append(
        _patch("custom_components.bolletterepublic.import_service.async_update_statistics", stats_mock)
    )
    import_mock = AsyncMock(return_value=None)
    patches.append(
        _patch("custom_components.bolletterepublic.statistics.async_import_statistics", import_mock)
    )
    patches.append(
        _patch("custom_components.bolletterepublic.statistics.get_last_statistics", lambda *a, **k: {})
    )
    for p_ in patches:
        p_.start()
    try:
        await _flow_entra(hass, mock_api)
        await hass.async_block_till_done()
        entry = hass.config_entries.async_entries(DOMAIN)[0]
        assert entry.state.name == "LOADED"
        n = await async_import_storico(hass, entry, 365)
        assert n == 3  # 3 mesi importati
        # statistiche chiamate con lo statistic_id corretto e unita' kWh
        assert stats_mock.called
        kwargs = stats_mock.call_args.kwargs
        assert kwargs.get("unit") == "kWh"
        # statistic_id = entity_id del sensore consumo_totale (link Energy Dashboard)
        from homeassistant.helpers import entity_registry as er

        ent_reg = er.async_get(hass)
        eid = ent_reg.async_get_entity_id("sensor", DOMAIN, f"{UTENZA_LUCE}_consumo_totale")
        assert kwargs.get("sid") == eid
        # end-to-end: async_update_statistics reale -> metadata con statistic_id
        from custom_components.bolletterepublic.statistics import async_update_statistics
        await async_update_statistics(hass, UTENZA_LUCE, monthly, unit="kWh", sid=eid)
        assert import_mock.called
        meta = import_mock.call_args.args[1]
        assert meta["statistic_id"] == eid
        assert meta["unit_of_measurement"] == "kWh"
        assert meta["has_sum"] is True
        rows = list(import_mock.call_args.args[2])
        assert len(rows) == 92  # 31+30+31 giorni (mar-apr-mag fixture)
        assert rows[-1]["sum"] == pytest.approx(58.85 + 181.48 + 187.52, abs=0.1)
        # le letture passano con le date originali (oggetti monthly con .mese)
        letture = stats_mock.call_args.args[2] if len(stats_mock.call_args.args) > 2 else kwargs.get("letture")
        assert [l.mese for l in letture] == ["2026-03", "2026-04", "2026-05"]
    finally:
        for p_ in patches:
            p_.stop()


async def test_statistiche_scritte_e_leggibili(recorder_mock, hass: HomeAssistant, mock_api):
    """End-to-end con recorder reale: import -> statistiche nel DB leggibili via
    statistics_during_period (la stessa API usata dalla Energy Dashboard)."""
    from unittest.mock import AsyncMock, patch as _patch
    from conftest import load_fixture
    from custom_components.bolletterepublic.import_service import async_import_storico
    from custom_components.bolletterepublic.pyportale.models import LetturaMensile
    from homeassistant.components.recorder.statistics import statistics_during_period
    from homeassistant.helpers import entity_registry as er
    import datetime as dt

    monthly = [
        LetturaMensile(mese=m["mese"], valore=m["valore"], fasce=m.get("fasce", {}))
        for m in load_fixture("letture_monthly_2026.json")["letture"]
    ]
    patches = _patch_client()
    patches.append(
        _patch(
            "custom_components.bolletterepublic.pyportale.client.PyPortaleClient.get_utenze",
            AsyncMock(
                return_value=[
                    Utenza(
                        id=UTENZA_LUCE, tipo="elettrica", operatore="Enel Energia",
                        pod=UTENZA_LUCE, tipo_misura="mensile", unita="kWh",
                        aggiornato_al="2026-12-04T15:02:01+01:00",
                    )
                ]
            ),
        )
    )
    patches.append(
        _patch(
            "custom_components.bolletterepublic.pyportale.client.PyPortaleClient.get_letture",
            AsyncMock(return_value=Page(items=monthly, next_cursor=None)),
        )
    )
    for p_ in patches:
        p_.start()
    try:
        await _flow_entra(hass, mock_api)
        await hass.async_block_till_done()
        entry = hass.config_entries.async_entries(DOMAIN)[0]
        assert entry.state.name == "LOADED"
        n = await async_import_storico(hass, entry, 365)
        await hass.async_block_till_done()
        from homeassistant.components.recorder import get_instance

        await get_instance(hass).async_block_till_done()  # flush coda recorder
        assert n == 10

        ent_reg = er.async_get(hass)
        eid = ent_reg.async_get_entity_id("sensor", DOMAIN, f"{UTENZA_LUCE}_consumo_totale")
        assert eid, "sensore consumo_totale non trovato in entity registry"
        stats = await hass.async_add_executor_job(
            statistics_during_period,
            hass,
            dt.datetime(2026, 1, 1, tzinfo=dt.timezone.utc),
            dt.datetime(2026, 12, 31, tzinfo=dt.timezone.utc),
            {eid},
            "day",
            {"kWh": "kWh"},
            {"sum", "state"},
        )
        await hass.async_block_till_done()
        rows = stats.get(eid, [])
        assert len(rows) >= 300, f"righe statistiche: {len(rows)}"
        totale = rows[-1]["sum"] - (rows[0]["sum"] - rows[0]["change"] if rows[0].get("change") else 0)
        print("RIGHE:", len(rows), "totale periodo:", totale)
        assert len(rows) >= 300
    finally:
        for p_ in patches:
            p_.stop()
