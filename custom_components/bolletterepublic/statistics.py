"""Import delle letture orarie nelle statistiche del recorder (Energy Dashboard).

Logica pura (merge, retro-correzioni, DST) in data_logic.py; qui solo il
trasporto verso recorder.statistics.
"""
from __future__ import annotations

from typing import Dict

from homeassistant.core import HomeAssistant, callback
from homeassistant.components.recorder.statistics import (
    async_import_statistics,
    get_last_statistics,
)
from homeassistant.util.dt import UTC

from .pyportale.models import LetturaOraria

from .const import CONF_UTENZA_ID, DOMAIN
from .data_logic import (
    letture_mensili_to_daily_stat_rows,
    letture_to_stat_rows,
    merge_stat_rows,
    statistic_id,
)


def consumption_statistic_id(hass: HomeAssistant, utenza_id: str) -> str:
    """statistic_id = entity_id del sensore consumo_totale: la Energy Dashboard
    (individual device) legge le statistiche collegate a quell'entity."""
    from homeassistant.helpers import entity_registry as er

    ent_reg = er.async_get(hass)
    entry = ent_reg.async_get_entity_id("sensor", DOMAIN, f"{utenza_id}_consumo_totale")
    return entry or statistic_id(utenza_id)


async def async_update_statistics(
    hass: HomeAssistant,
    utenza_id: str,
    letture: list,
    unit: str = "kWh",
    sid: str | None = None,
) -> None:
    """Importa/aggiorna le statistiche di consumo per l'utenza.

    Legge le statistiche esistenti (sopravvive ai riavvii), applica le
    nuove letture con gestione retro-correzioni e reimporta la serie.
    """
    sid = sid or consumption_statistic_id(hass, utenza_id)
    metadata = {
        "statistic_id": sid,  # deve essere un entity_id valido (collega al sensore)
        "name": f"Consumo {utenza_id}",
        "has_mean": False,
        "has_sum": True,
        # async_import_statistics accetta solo source="recorder" (fonte interna)
        "source": "recorder",
        "unit_of_measurement": unit,
    }
    last = await hass.async_add_executor_job(
        get_last_statistics, hass, 1, sid, True, {"sum", "state"}
    )
    existing: Dict = {}
    if last.get(sid):
        # start (UTC) -> sum cumulativa; lo state si ricava dalla merge
        existing = {row["start"]: row.get("state", 0.0) for row in last[sid]}
    if letture and hasattr(letture[0], "mese"):
        # utenze mensili: distribuzione giornaliera (stima uniforme)
        nuove = letture_mensili_to_daily_stat_rows(letture)
    else:
        nuove = letture_to_stat_rows(letture)
    rows = merge_stat_rows(existing, nuove)
    async_import_statistics(
        hass,
        metadata,
        [
            {
                "start": row.start,
                "state": row.state,
                "sum": row.sum,
            }
            for row in rows
        ],
    )
