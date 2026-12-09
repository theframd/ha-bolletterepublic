"""Test Fase 5: gas in Smc (no conversione kWh) + import_storico."""
from __future__ import annotations

from datetime import date

import pytest

from conftest import load_fixture

from custom_components.bolletterepublic.gas_logic import (
    IMPORT_STORICO_DEFAULT_GIORNI,
    UNITA_GAS,
    consumo_totale_smc,
    filtra_letture_range,
    gas_statistic_id,
    letture_gas_to_stat_rows,
    range_import,
    valida_giorni_import,
)

UTENZA_GAS = "IT0000000000000"


async def test_letture_gas_in_smc_dal_portale(make_client):
    routes = {f"/utenze/{UTENZA_GAS}/letture": "letture_gas_daily.json"}
    client, _ = make_client(routes)
    page = await client.get_letture(UTENZA_GAS, granularity="daily")
    assert len(page) == 3
    assert consumo_totale_smc(list(page)) == pytest.approx(3.20 + 4.10 + 2.75)
    assert UNITA_GAS == "Smc"  # niente kWh


def test_gas_statistic_id():
    sid = gas_statistic_id(UTENZA_GAS)
    assert sid.endswith(":consumo_gas_it0000000000000")
    assert sid == sid.lower()
    assert "gas" in sid


def test_valida_giorni_import():
    assert valida_giorni_import(365) == 365
    assert valida_giorni_import(1) == 1
    with pytest.raises(ValueError):
        valida_giorni_import(0)
    with pytest.raises(ValueError):
        valida_giorni_import(731)
    with pytest.raises(ValueError):
        valida_giorni_import(True)
    with pytest.raises(ValueError):
        valida_giorni_import("365")
    assert IMPORT_STORICO_DEFAULT_GIORNI == 365


def test_range_import():
    da, a = range_import(30, oggi=date(2026, 12, 4))
    assert a == date(2026, 12, 4)
    assert da == date(2026, 11, 4)


def test_filtra_letture_range():
    letture = [
        {"giorno": "2026-11-01", "valore": 3.20},
        {"giorno": "2026-11-02", "valore": 4.10},
        {"giorno": "2026-11-03", "valore": 2.75},
    ]
    from custom_components.bolletterepublic.pyportale.models import LetturaGiornaliera

    l = [LetturaGiornaliera(giorno=x["giorno"], valore=x["valore"]) for x in letture]
    dentro = filtra_letture_range(l, date(2026, 11, 2), date(2026, 12, 4))
    assert [x.giorno for x in dentro] == ["2026-11-02", "2026-11-03"]


def test_gas_stat_rows_cumulativa_smc():
    from custom_components.bolletterepublic.pyportale.models import LetturaGiornaliera

    l = [
        LetturaGiornaliera(giorno="2026-11-02", valore=4.10),
        LetturaGiornaliera(giorno="2026-11-01", valore=3.20),
    ]
    rows = letture_gas_to_stat_rows(l)
    assert [r.giorno for r in rows] == ["2026-11-01", "2026-11-02"]
    assert [r.sum for r in rows] == [3.20, 7.30]
    assert all(r.state > 0 for r in rows)
