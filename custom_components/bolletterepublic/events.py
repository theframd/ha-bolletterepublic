"""Fase 6 (wrapper HA): polling /eventi -> eventi HA + issue Riparazioni.

La logica (dedup, cursore, classificazione) e' in events_logic.py.
Il cursore e' persistito nei dati della config entry.
"""
from __future__ import annotations

from typing import Optional, Set

from homeassistant.core import HomeAssistant
from homeassistant.helpers.issue_registry import async_create_issue, async_delete_issue

from .const import CONF_UTENZA_ID, DOMAIN
from .events_logic import (
    classifica,
    dedup_e_aggiorna_cursore,
    errori_pagamenti_aperti,
    evento_ha_name,
    repairs_issue_id,
)

CONF_ULTIMO_EVENTO = "ultimo_evento_id"


class EventProcessor:
    """Processa gli eventi del coordinator: dedup, fire HA, repairs."""

    def __init__(self, hass: HomeAssistant, entry) -> None:
        self._hass = hass
        self._entry = entry
        self._utenza_id = entry.data[CONF_UTENZA_ID]
        self._visti: Set[str] = set(entry.data.get("eventi_visti", []))

    async def async_process(self, eventi) -> None:
        ultimo_cursore = self._entry.data.get(CONF_ULTIMO_EVENTO)
        nuovi, self._visti, cursore = dedup_e_aggiorna_cursore(
            eventi, self._visti, ultimo_cursore
        )
        for e in nuovi:
            self._hass.bus.async_fire(evento_ha_name(e.tipo), dict(e.dati, evento_id=e.id, utenza_id=e.utenza_id))
        if cursore != ultimo_cursore:
            self._hass.config_entries.async_update_entry(
                self._entry,
                data={
                    **self._entry.data,
                    CONF_ULTIMO_EVENTO: cursore,
                    "eventi_visti": sorted(self._visti)[-500:],  # retention bounded
                },
            )
        await self._async_update_repairs(eventi)

    async def _async_update_repairs(self, eventi) -> None:
        aperti = errori_pagamenti_aperti(eventi, self._utenza_id)
        for e in aperti:
            async_create_issue(
                self._hass,
                DOMAIN,
                repairs_issue_id(e.bolletta_id),
                is_fixable=False,
                severity="warning",
                translation_key="errore_pagamenti",
                translation_placeholders={
                    "bolletta_id": e.bolletta_id or "",
                    "tipo_errore": e.tipo_errore or "",
                    "importo": str(e.importo or ""),
                },
            )
        # chiudi le issue delle bollette risolte
        risolti = {
            e.dati.get("bolletta_id")
            for e in eventi
            if e.tipo == "errore_pagamenti" and e.dati.get("risolto")
        }
        for bolletta_id in risolti:
            async_delete_issue(self._hass, DOMAIN, repairs_issue_id(bolletta_id))
