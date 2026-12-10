"""Integrazione BolletteRepublic per Home Assistant.

Fase 2: setup/unload della config entry (una per utenza), device registry
e gestione del contratto errori: 404 utenza-non-trovata -> entry disabilitata,
401 token-invalid -> flusso di re-auth.

Nota: gli import di `homeassistant` sono dentro le funzioni cosi' che la
logica pura (flow_logic) resta importabile e testabile senza il pacchetto HA.
"""
from __future__ import annotations

from .const import CONF_UTENZA_ID, DOMAIN

PLATFORMS: list[str] = ["sensor", "binary_sensor"]


async def async_setup_entry(hass, entry) -> bool:
    """Set up di una singola utenza.

    Verifica il contratto all'avvio: se l'utenza non esiste piu' (404) la
    entry viene disabilitata; se il token e' invalido (401) parte il re-auth.
    """
    from homeassistant.config_entries import ConfigEntryDisabler
    from homeassistant.exceptions import ConfigEntryNotReady
    from homeassistant.helpers import device_registry as dr
    from homeassistant.helpers.aiohttp_client import async_get_clientsession

    from .pyportale import ApiError, AuthError, UtenzaNotFoundError

    from .flow_logic import check_utenza_exists

    token = entry.data["token"]
    utenza_id = entry.data[CONF_UTENZA_ID]
    try:
        await check_utenza_exists(async_get_clientsession(hass), token, utenza_id)
    except UtenzaNotFoundError:
        # 404 utenza-non-trovata: entry disabilitata (no reload dentro il setup)
        entry.disabled_by = ConfigEntryDisabler.USER
        return False
    except AuthError:
        entry.async_start_reauth(hass)
        return False
    except ApiError:
        # 5xx / rete: riprova al prossimo setup automatico
        raise ConfigEntryNotReady from None

    from .coordinator import DailyCoordinator, HourlyCoordinator
    from .statistics import async_update_statistics

    hourly = HourlyCoordinator(hass, entry.data)
    daily = DailyCoordinator(hass, entry.data)
    await hourly.async_config_entry_first_refresh()
    await daily.async_config_entry_first_refresh()

    # importa le letture (orarie/giornaliere/mensili) nelle statistiche
    def _import_stats():
        d = daily.data
        if d and d.letture:
            hass.async_create_task(
                async_update_statistics(hass, utenza_id, list(d.letture), unit="kWh")
            )

    entry.async_on_unload(hourly.async_add_listener(_import_stats))
    entry.async_on_unload(daily.async_add_listener(_import_stats))

    from .events import EventProcessor

    processor = EventProcessor(hass, entry)
    entry.async_on_unload(
        hourly.async_add_listener(
            lambda: hass.async_create_task(processor.async_process(list(hourly.data.eventi)))
        )
    )

    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = {
        "token": token,
        "utenza_id": utenza_id,
        "hourly": hourly,
        "daily": daily,
        "event_processor": processor,
    }

    # un device separato per utenza, nominato per tipo: "Elettricità <POD>" / "Gas <PDR>"
    from .flow_logic import device_name

    daily_data = hass.data.get(DOMAIN, {}).get(entry.entry_id, {}).get("daily")
    nome = entry.title
    if daily_data is not None and daily_data.data and daily_data.data.utenza:
        nome = device_name(daily_data.data.utenza)
    device_registry = dr.async_get(hass)
    device_registry.async_get_or_create(
        config_entry_id=entry.entry_id,
        identifiers={(DOMAIN, utenza_id)},
        name=nome,
        manufacturer="BolletteRepublic",
    )

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass, entry) -> bool:
    """Unload: le piattaforme sono vuote in Fase 2, si limita a ripulire."""
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unload_ok:
        hass.data[DOMAIN].pop(entry.entry_id, None)
    return unload_ok


async def async_setup(hass, config) -> bool:
    """Registra il servizio import_storico (Fase 5)."""
    import voluptuous as vol
    from homeassistant.core import ServiceCall
    from homeassistant.helpers import config_validation as cv

    from .gas_logic import range_import, valida_giorni_import

    schema = vol.Schema(
        {vol.Optional("giorni", default=365): vol.All(cv.positive_int, valida_giorni_import)}
    )

    async def _handle_import(call: ServiceCall) -> None:
        from .import_service import async_import_storico

        giorni = call.data["giorni"]
        range_import(giorni)  # valida
        for entry in hass.config_entries.async_entries(DOMAIN):
            if entry.state.name == "LOADED":
                await async_import_storico(hass, entry, giorni)

    hass.services.async_register(DOMAIN, "import_storico", _handle_import, schema=schema)
    return True


async def async_get_config_entry_diagnostics(hass, entry):
    """Diagnostica: dati della entry REDATTI (mai il token)."""
    from .diagnostics_logic import diagnostics_from_entry

    data = hass.data.get(DOMAIN, {}).get(entry.entry_id, {})
    return diagnostics_from_entry(
        dict(entry.data),
        extra={
            "version": "0.1.0",
            "coordinators": list(data.keys()),
            "ultimo_evento": data.get("hourly").data.ultimo_evento_id
            if data.get("hourly") and data["hourly"].data
            else None,
        },
    )
