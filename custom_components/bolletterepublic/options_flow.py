"""OptionsFlow: override manuale del coefficiente di conversione gas Smc->kWh."""
from __future__ import annotations

import voluptuous as vol
from homeassistant import config_entries
from homeassistant.core import callback

from .const import CONF_COEFF_KWH, DOMAIN
from .gas_logic import valida_coefficiente


class BollettePublicOptionsFlow(config_entries.OptionsFlow):
    @callback
    def __init__(self, config_entry) -> None:
        self._entry = config_entry

    async def async_step_init(self, user_input=None):
        if user_input is not None:
            return self.async_create_entry(data={CONF_COEFF_KWH: float(user_input[CONF_COEFF_KWH])})
        current = self._entry.options.get(CONF_COEFF_KWH)
        schema = vol.Schema({
            vol.Required(CONF_COEFF_KWH, default=current or 10.69): vol.All(
                vol.Coerce(float), valida_coefficiente
            )
        })
        return self.async_show_form(step_id="init", data_schema=schema)
