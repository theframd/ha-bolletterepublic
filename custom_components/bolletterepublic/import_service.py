"""Import retroattivo: scarica il passato e scrive nelle statistiche recorder
con le date originali (la Energy Dashboard mostra subito lo storico).
"""
from __future__ import annotations

from homeassistant.core import HomeAssistant

from .const import CONF_UTENZA_ID, DOMAIN
from .data_logic import (
    letture_mensili_to_stat_rows,
    letture_to_stat_rows,
    merge_stat_rows,
    statistic_id,
)
from .gas_logic import kwh_statistic_id, smc_to_kwh
from .import_logic import build_import_range
from .statistics import async_update_statistics, consumption_statistic_id
from .api_client import build_client


async def async_import_storico(hass: HomeAssistant, entry, giorni: int) -> int:
    """Scarica gli ultimi `giorni` giorni di letture e le importa in recorder.

    Ritorna il numero di letture importate.
    """
    data = hass.data[DOMAIN][entry.entry_id]
    daily = data["daily"]
    client = build_client(hass, entry.data["token"])
    utenza_id = entry.data[CONF_UTENZA_ID]

    granularity = daily._granularity or "monthly"
    from_, to = build_import_range(giorni)

    # paginazione con next_cursor
    letture = []
    cursor = None
    while True:
        page = await client.get_letture(
            utenza_id, granularity=granularity, from_=from_, to=to, cursor=cursor
        )
        letture.extend(page.items)
        if not page.next_cursor:
            break
        cursor = page.next_cursor

    if not letture:
        return 0

    is_gas = bool(daily.data and daily.data.utenza and daily.data.utenza.is_gas)
    if is_gas:
        unit = "m³"  # Smc del contratto, unita' HA valida per gas
        sid = f"{DOMAIN}:consumo_gas_{utenza_id.lower()}"
        await async_update_statistics(hass, utenza_id, letture, unit=unit, sid=sid)
        # equivalente kWh per la Energy Dashboard
        coeff = entry.options.get(
            "coefficiente_conversione_kwh",
            daily.data.utenza.coefficiente_conversione_kwh,
        )
        if coeff is not None:
            kwh = [
                type(l)(**{**l.__dict__, "valore": smc_to_kwh(l.valore, coeff)})
                if hasattr(l, "__dict__") else l
                for l in letture
            ]
            await async_update_statistics(
                hass, utenza_id, kwh, unit="kWh", sid=kwh_statistic_id(utenza_id)
            )
    else:
        await async_update_statistics(
            hass,
            utenza_id,
            letture,
            unit="kWh",
            sid=consumption_statistic_id(hass, utenza_id),
        )
    return len(letture)
