"""Sensori della Fase 3: consumo_totale, consumo_oggi, ultima_lettura."""
from __future__ import annotations

from datetime import date

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import CONF_UTENZA_ID, DOMAIN
from .coordinator import DailyCoordinator, HourlyCoordinator
from .data_logic import (
    consumo_totale,
    entity_keys_for_utenza,
    ultima_lettura_attributes,
    ultimo_mese_consuntivato,
)


class _Base(CoordinatorEntity, SensorEntity):
    _attr_has_entity_name = True

    def __init__(self, coordinator, entry) -> None:
        super().__init__(coordinator)
        self._utenza_id = entry.data[CONF_UTENZA_ID]
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, self._utenza_id)},
        )


class ConsumoTotaleSensor(_Base):
    """Somma della serie giornaliera (kWh/Smc), state_class total_increasing."""

    _attr_device_class = SensorDeviceClass.ENERGY
    _attr_state_class = SensorStateClass.TOTAL_INCREASING
    _attr_native_unit_of_measurement = "kWh"
    _attr_translation_key = "consumo_totale"

    def __init__(self, coordinator: DailyCoordinator, entry) -> None:
        super().__init__(coordinator, entry)
        self._attr_unique_id = f"{self._utenza_id}_consumo_totale"

    @property
    def native_value(self):
        if not self.coordinator.data or not self.coordinator.data.letture:
            return None
        return consumo_totale(self.coordinator.data.letture)



class UltimaLetturaSensor(_Base):
    _attr_translation_key = "ultima_lettura"

    def __init__(self, coordinator: HourlyCoordinator, entry) -> None:
        super().__init__(coordinator, entry)
        self._attr_unique_id = f"{self._utenza_id}_ultima_lettura"

    @property
    def native_value(self):
        if not self.coordinator.data:
            return None
        return self.coordinator.data.ultima.valore

    @property
    def extra_state_attributes(self):
        if not self.coordinator.data:
            return {}
        return ultima_lettura_attributes(
            self.coordinator.data.ultima, self.coordinator.data.oggi
        )


# --------------------------------------------------------------------- #
#  Fase 4: entità economiche ed Energy Dashboard completa               #
# --------------------------------------------------------------------- #

from datetime import date as _date

from homeassistant.components.sensor import SensorDeviceClass as _SDC
from homeassistant.const import UnitOfEnergy, UnitOfVolume  # noqa: F401

from .economics_logic import (
    consumo_per_fascia,
    costo_fisso_mese,
    is_spesa_progressiva,
    prezzo_attuale,
    spesa_mese_corrente,
)


class SpesaMeseCorrenteSensor(_Base):
    """Spesa del mese corrente (progressiva se in_corso)."""

    _attr_device_class = _SDC.MONETARY
    _attr_state_class = SensorStateClass.TOTAL
    _attr_native_unit_of_measurement = "EUR"
    _attr_translation_key = "spesa_mese_corrente"

    def __init__(self, coordinator: DailyCoordinator, entry) -> None:
        super().__init__(coordinator, entry)
        self._attr_unique_id = f"{self._utenza_id}_spesa_mese_corrente"

    @property
    def native_value(self):
        if not self.coordinator.data:
            return None
        return spesa_mese_corrente(
            self.coordinator.data.spese, _date.today().strftime("%Y-%m")
        )

    @property
    def extra_state_attributes(self):
        if not self.coordinator.data:
            return {}
        return {
            "in_corso": is_spesa_progressiva(
                self.coordinator.data.spese, _date.today().strftime("%Y-%m")
            )
        }


class PrezzoEnergiaSensor(_Base):
    """Prezzo attuale €/kWh (per la Energy Dashboard come costo)."""

    _attr_device_class = _SDC.MONETARY
    _attr_native_unit_of_measurement = "EUR/kWh"
    _attr_translation_key = "prezzo_energia"

    def __init__(self, coordinator: DailyCoordinator, entry) -> None:
        super().__init__(coordinator, entry)
        self._attr_unique_id = f"{self._utenza_id}_prezzo_energia"

    @property
    def native_value(self):
        if not self.coordinator.data:
            return None
        return prezzo_attuale(self.coordinator.data.prezzi)


class CostiFissiMeseSensor(_Base):
    _attr_device_class = _SDC.MONETARY
    _attr_native_unit_of_measurement = "EUR"
    _attr_translation_key = "costi_fissi_mese"

    def __init__(self, coordinator: DailyCoordinator, entry) -> None:
        super().__init__(coordinator, entry)
        self._attr_unique_id = f"{self._utenza_id}_costi_fissi_mese"

    @property
    def native_value(self):
        if not self.coordinator.data:
            return None
        return costo_fisso_mese(self.coordinator.data.costi_fissi)


class ConsumoFasciaSensor(_Base):
    """Consumo kWh di una singola fascia (F1/F2/F3)."""

    _attr_device_class = SensorDeviceClass.ENERGY
    _attr_state_class = SensorStateClass.TOTAL_INCREASING
    _attr_native_unit_of_measurement = "kWh"

    def __init__(self, coordinator: DailyCoordinator, entry, fascia: str) -> None:
        super().__init__(coordinator, entry)
        self._fascia = fascia
        self._attr_translation_key = f"consumo_{fascia.lower()}"
        self._attr_unique_id = f"{self._utenza_id}_consumo_{fascia.lower()}"

    @property
    def native_value(self):
        if not self.coordinator.data or not self.coordinator.data.letture:
            return None
        return consumo_per_fascia(self.coordinator.data.letture).get(self._fascia)


async def async_setup_entry(hass, entry, async_add_entities) -> None:  # noqa: F811
    hourly: HourlyCoordinator = hass.data[DOMAIN][entry.entry_id]["hourly"]
    daily: DailyCoordinator = hass.data[DOMAIN][entry.entry_id]["daily"]
    utenza = daily.data.utenza if daily.data else None
    is_gas = bool(utenza and utenza.is_gas)
    fasce = bool(utenza and utenza.fasce_abilitate)
    keys = entity_keys_for_utenza(is_gas, fasce)

    entities = [UltimaLetturaSensor(hourly, entry), UltimoRisparmioSensor(hourly, entry)]
    if "consumo_totale" in keys:
        entities.append(ConsumoTotaleSensor(daily, entry))
    if "consumo_totale_smc" in keys:
        entities.append(ConsumoTotaleSmcSensor(daily, entry))
    if "consumo_totale_kwh" in keys:
        entities.append(ConsumoTotaleKwhSensor(daily, entry))
    if "ultimo_mese" in keys:
        entities.append(ConsumoUltimoMeseSensor(daily, entry))
    entities += [
        SpesaMeseCorrenteSensor(daily, entry),
        PrezzoEnergiaSensor(daily, entry),
        CostiFissiMeseSensor(daily, entry),
    ]
    for fascia in ("F1", "F2", "F3"):
        if f"consumo_{fascia.lower()}" in keys:
            entities.append(ConsumoFasciaSensor(daily, entry, fascia))
    async_add_entities(entities)


# --------------------------------------------------------------------- #
#  Fase 5: gas in Smc (no conversione kWh)                              #
# --------------------------------------------------------------------- #

from .gas_logic import UNITA_GAS, consumo_totale_smc


class ConsumoTotaleSmcSensor(_Base):
    """Consumo gas in Smc: unita' naturale del portale, niente kWh."""

    _attr_device_class = _SDC.GAS
    _attr_state_class = SensorStateClass.TOTAL_INCREASING
    _attr_native_unit_of_measurement = UNITA_GAS
    _attr_translation_key = "consumo_totale_smc"

    def __init__(self, coordinator: DailyCoordinator, entry) -> None:
        super().__init__(coordinator, entry)
        self._attr_unique_id = f"{self._utenza_id}_consumo_totale_smc"

    @property
    def native_value(self):
        if not self.coordinator.data or not self.coordinator.data.letture:
            return None
        return consumo_totale_smc(self.coordinator.data.letture)


# --------------------------------------------------------------------- #
#  Fase 6: sensor.ultimo_risparmio (EUR/anno)                           #
# --------------------------------------------------------------------- #

from .events_logic import ultimo_risparmio


class UltimoRisparmioSensor(_Base):
    _attr_device_class = _SDC.MONETARY
    _attr_native_unit_of_measurement = "EUR/anno"
    _attr_translation_key = "ultimo_risparmio"

    def __init__(self, coordinator: HourlyCoordinator, entry) -> None:
        super().__init__(coordinator, entry)
        self._attr_unique_id = f"{self._utenza_id}_ultimo_risparmio"

    @property
    def native_value(self):
        if not self.coordinator.data:
            return None
        r = ultimo_risparmio(self.coordinator.data.eventi, self._utenza_id)
        return r.risparmio_annuo if r else None

    @property
    def extra_state_attributes(self):
        if not self.coordinator.data:
            return {}
        r = ultimo_risparmio(self.coordinator.data.eventi, self._utenza_id)
        if not r:
            return {}
        return {
            "risparmio_mensile": r.risparmio_mensile,
            "operatore_proposto": r.operatore_proposto,
            "validita_offerta": r.validita_offerta,
        }


# --------------------------------------------------------------------- #
#  Equivalente kWh del gas (coefficiente dal contratto o override)      #
# --------------------------------------------------------------------- #

from .const import CONF_COEFF_KWH
from .gas_logic import smc_to_kwh


class ConsumoTotaleKwhSensor(_Base):
    """Consumo gas convertito in kWh (per Energy Dashboard). Solo utenze gas."""

    _attr_device_class = _SDC.ENERGY
    _attr_state_class = SensorStateClass.TOTAL_INCREASING
    _attr_native_unit_of_measurement = "kWh"
    _attr_translation_key = "consumo_totale_kwh"

    def __init__(self, coordinator: DailyCoordinator, entry) -> None:
        super().__init__(coordinator, entry)
        self._attr_unique_id = f"{self._utenza_id}_consumo_totale_kwh"
        self._entry = entry

    @property
    def native_value(self):
        data = self.coordinator.data
        if not data or not data.letture or not data.utenza or not data.utenza.is_gas:
            return None
        coeff = self._entry.options.get(
            CONF_COEFF_KWH, data.utenza.coefficiente_conversione_kwh
        )
        if coeff is None:
            return None
        return smc_to_kwh(consumo_totale_smc(data.letture), coeff)


# --------------------------------------------------------------------- #
#  Ultimo mese consuntivato (utile per utenze a misura mensile)         #
# --------------------------------------------------------------------- #


class ConsumoUltimoMeseSensor(_Base):
    """Valore dell'ultimo mese (o giorno) consuntivato dalla serie letture."""

    _attr_device_class = _SDC.ENERGY
    _attr_native_unit_of_measurement = "kWh"
    _attr_translation_key = "consumo_ultimo_mese"

    def __init__(self, coordinator: DailyCoordinator, entry) -> None:
        super().__init__(coordinator, entry)
        self._attr_unique_id = f"{self._utenza_id}_consumo_ultimo_mese"

    @property
    def native_value(self):
        data = self.coordinator.data
        if not data or not data.letture:
            return None
        return ultimo_mese_consuntivato(data.letture).valore

    @property
    def extra_state_attributes(self):
        data = self.coordinator.data
        if not data or not data.letture:
            return {}
        u = ultimo_mese_consuntivato(data.letture)
        return {"periodo": getattr(u, "mese", None) or getattr(u, "giorno", None)}
