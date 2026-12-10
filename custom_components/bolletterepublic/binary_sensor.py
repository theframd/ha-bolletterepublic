"""binary_sensor.aggiornamento: True se i dati sono recenti (aggiornato_al)."""
from __future__ import annotations

from homeassistant.components.binary_sensor import BinarySensorEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import CONF_UTENZA_ID, DOMAIN
from .coordinator import DailyCoordinator, HourlyCoordinator
from .data_logic import is_fresh


class AggiornamentoSensor(CoordinatorEntity, BinarySensorEntity):
    """On se atualizado_al dell'utenza e' entro STALENESS_HOURS (72h)."""

    _attr_has_entity_name = True
    _attr_translation_key = "aggiornamento"

    def __init__(self, coordinator: DailyCoordinator, entry) -> None:
        super().__init__(coordinator)
        self._utenza_id = entry.data[CONF_UTENZA_ID]
        self._attr_unique_id = f"{self._utenza_id}_aggiornamento"
        self._attr_device_info = DeviceInfo(identifiers={(DOMAIN, self._utenza_id)})

    @property
    def is_on(self) -> bool | None:
        if not self.coordinator.data:
            return None
        return is_fresh(self.coordinator.data.utenza_aggiornato_al)


# --------------------------------------------------------------------- #
#  Fase 6: binary_sensor.errore_pagamenti (on fino a risolto)           #
# --------------------------------------------------------------------- #

from .events_logic import errori_pagamenti_aperti


class ErrorePagamentiSensor(CoordinatorEntity, BinarySensorEntity):
    _attr_has_entity_name = True
    _attr_translation_key = "errore_pagamenti"

    def __init__(self, coordinator: HourlyCoordinator, entry) -> None:
        super().__init__(coordinator)
        self._utenza_id = entry.data[CONF_UTENZA_ID]
        self._attr_unique_id = f"{self._utenza_id}_errore_pagamenti"
        self._attr_device_info = DeviceInfo(identifiers={(DOMAIN, self._utenza_id)})

    @property
    def is_on(self) -> bool | None:
        if not self.coordinator.data:
            return None
        return len(errori_pagamenti_aperti(self.coordinator.data.eventi, self._utenza_id)) > 0


async def async_setup_entry(hass, entry, async_add_entities) -> None:  # noqa: F811
    hourly: HourlyCoordinator = hass.data[DOMAIN][entry.entry_id]["hourly"]
    daily: DailyCoordinator = hass.data[DOMAIN][entry.entry_id]["daily"]
    async_add_entities(
        [AggiornamentoSensor(daily, entry), ErrorePagamentiSensor(hourly, entry)]
    )
