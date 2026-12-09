"""Config flow dell'integrazione BolletteRepublic (Fase 2).

Passi:
- user: incolla il Bearer token -> validato con GET /me + GET /utenze
- utenze: checkbox multi-selezione -> UNA config entry per utenza
- reauth / reauth_confirm: token revocato (401) -> reinserimento token
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

import voluptuous as vol
from homeassistant import config_entries
from homeassistant.data_entry_flow import FlowResult
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .pyportale import ApiError, AuthError, RateLimitError, UtenzaNotFoundError

from .const import CONF_TOKEN, CONF_UTENZA_ID, CONF_UTENZE, DOMAIN
from .flow_logic import (
    build_entries,
    entry_unique_id,
    utenza_label,
    validate_token,
)

STEP_USER_SCHEMA = vol.Schema({vol.Required(CONF_TOKEN): str})


class BollettePublicConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Flusso di configurazione: token -> selezione utenze -> entry per utenza."""

    VERSION = 1

    def __init__(self) -> None:
        self._token: Optional[str] = None
        self._profilo = None
        self._utenze: List = []

    async def async_step_user(
        self, user_input: Optional[Dict[str, Any]] = None
    ) -> FlowResult:
        errors: Dict[str, str] = {}
        if user_input is not None:
            token = user_input[CONF_TOKEN].strip()
            try:
                result = await validate_token(async_get_clientsession(self.hass), token)
            except AuthError:
                errors["base"] = "invalid_auth"
            except RateLimitError:
                errors["base"] = "rate_limited"
            except ApiError:
                errors["base"] = "cannot_connect"
            except Exception:  # noqa: BLE001 - errori di rete imprevisti
                errors["base"] = "unknown"
            else:
                self._token = token
                self._profilo = result.profilo
                self._utenze = result.utenze
                return await self.async_step_utenze()
        return self.async_show_form(
            step_id="user", data_schema=STEP_USER_SCHEMA, errors=errors
        )

    async def async_step_utenze(
        self, user_input: Optional[Dict[str, Any]] = None
    ) -> FlowResult:
        errors: Dict[str, str] = {}
        if user_input is not None:
            ids_selezionati = set(user_input.get(CONF_UTENZE) or [])
            selezionate = [u for u in self._utenze if u.id in ids_selezionati]
            if not selezionate:
                errors["base"] = "no_utenza"
            else:
                entries = build_entries(self._profilo, selezionate, self._token)
                # un flusso HA crea una sola entry: la prima via FlowResult,
                # le altre vengono aggiunte direttamente al registro.
                first, *rest = entries
                for extra in rest:
                    await self.async_set_unique_id(extra["unique_id"])
                    self._abort_if_unique_id_configured()
                    await self.hass.config_entries.async_add(
                        config_entries.ConfigEntry(
                            version=self.VERSION,
                            minor_version=1,
                            domain=DOMAIN,
                            title=extra["title"],
                            data=extra["data"],
                            source=config_entries.SOURCE_USER,
                            unique_id=extra["unique_id"],
                            options={},
                            discovery_keys={},
                            subentries_data={},
                        )
                    )
                await self.async_set_unique_id(first["unique_id"])
                self._abort_if_unique_id_configured()
                return self.async_create_entry(
                    title=first["title"], data=first["data"]
                )
        schema = vol.Schema(
            {
                vol.Required(CONF_UTENZE): cv.multi_select(
                    {u.id: utenza_label(u) for u in self._utenze}
                )
            }
        )
        return self.async_show_form(
            step_id="utenze", data_schema=schema, errors=errors
        )

    async def async_step_reauth(self, entry_data: Dict[str, Any]) -> FlowResult:
        """Avviato su 401 token-invalid: chiede di nuovo il token."""
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: Optional[Dict[str, Any]] = None
    ) -> FlowResult:
        errors: Dict[str, str] = {}
        reauth_entry = self._get_reauth_entry()
        if user_input is not None:
            token = user_input[CONF_TOKEN].strip()
            try:
                await validate_token(async_get_clientsession(self.hass), token)
            except AuthError:
                errors["base"] = "invalid_auth"
            except RateLimitError:
                errors["base"] = "rate_limited"
            except ApiError:
                errors["base"] = "cannot_connect"
            except Exception:  # noqa: BLE001
                errors["base"] = "unknown"
            else:
                self.hass.config_entries.async_update_entry(
                    reauth_entry, data={**reauth_entry.data, CONF_TOKEN: token}
                )
                await self.hass.config_entries.async_reload(reauth_entry.entry_id)
                return self.async_abort(reason="reauth_successful")
        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=STEP_USER_SCHEMA,
            errors=errors,
            description_placeholders={CONF_UTENZA_ID: reauth_entry.data.get(CONF_UTENZA_ID, "")},
        )
