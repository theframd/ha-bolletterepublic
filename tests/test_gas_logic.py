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
    assert UNITA_GAS == "m³"  # unita' HA valida per gas (Smc del contratto)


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


# --------------------------------------------------------------------- #
#  Conversione Smc->kWh e import retroattivo                             #
# --------------------------------------------------------------------- #

def test_smc_to_kwh():
    from custom_components.bolletterepublic.gas_logic import smc_to_kwh, valida_coefficiente, kwh_statistic_id

    assert smc_to_kwh(10.0, 10.69) == 106.9
    assert valida_coefficiente(10.71) == 10.71
    for bad in (0, 4.9, 15.1, True, "x"):
        with pytest.raises(ValueError):
            valida_coefficiente(bad)
    assert kwh_statistic_id(UTENZA_GAS).endswith(":consumo_gas_kwh_it0000000000000")


def test_build_import_range():
    from custom_components.bolletterepublic.import_logic import build_import_range

    da, a = build_import_range(365, oggi=date(2026, 12, 9))
    assert da.startswith("2025-12-09T00:00:00")
    assert a.startswith("2026-12-09T23:59:59")
    with pytest.raises(ValueError):
        build_import_range(0)
    with pytest.raises(ValueError):
        build_import_range(731)
