"""Coordinator della Fase 3: doppio poller.

- HourlyCoordinator (ogni ora): letture/latest + letture orarie del giorno
  (per gli attributi del sensore) + eventi incrementali (usati in Fase 6).
- DailyCoordinator (ogni giorno): letture giornaliere, spese, prezzi,
  costi fissi con updated_after (fetch incrementale).

La logica pura di mapping dati vive in data_logic.py (testata); qui solo
il trasporto e la gestione errori del contratto.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import date, timedelta
from typing import List, Optional

from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator

from .pyportale import ApiError, AuthError, RateLimitError, UtenzaNotFoundError
from .pyportale.models import Evento, LetturaGiornaliera, LetturaOraria, UltimaLettura

from .const import CONF_TOKEN, CONF_UTENZA_ID, DOMAIN
from .data_logic import fallback_granularity, granularity_for_tipo_misura, parse_iso_utc
from .api_client import build_client

LOGGER = logging.getLogger(__name__)

SCAN_INTERVAL_HOURLY = timedelta(hours=1)
SCAN_INTERVAL_DAILY = timedelta(days=1)


@dataclass
class HourlyData:
    ultima: UltimaLettura
    oggi: List[LetturaOraria]
    eventi: List[Evento]
    ultimo_evento_id: Optional[str] = None


@dataclass
class DailyData:
    letture: List[LetturaGiornaliera]
    spese: Optional[object] = None
    prezzi: Optional[object] = None
    costi_fissi: Optional[object] = None
    ultimo_aggiornamento: Optional[str] = None  # per updated_after
    utenza_aggiornato_al: Optional[str] = None  # campo atualizado_al di /utenze
    utenza: Optional[object] = None  # oggetto Utenza completo


async def _call(client, coro):
    """Esegue una chiamata mappando gli errori del contratto."""
    try:
        return await coro, None
    except (AuthError, UtenzaNotFoundError, RateLimitError, ApiError) as err:
        return None, err


class HourlyCoordinator(DataUpdateCoordinator[HourlyData]):
    def __init__(self, hass: HomeAssistant, entry_data: dict) -> None:
        super().__init__(
            hass,
            LOGGER,
            name=f"{DOMAIN}_hourly_{entry_data[CONF_UTENZA_ID]}",
            update_interval=SCAN_INTERVAL_HOURLY,
        )
        self._client = build_client(hass, entry_data[CONF_TOKEN])
        self._utenza_id = entry_data[CONF_UTENZA_ID]
        self._ultimo_evento_id: Optional[str] = None
        self._tipo_misura: Optional[str] = None

    async def _async_update_data(self) -> HourlyData:
        oggi = date.today().isoformat()
        # utenze non-orarie (mensili): niente chiamate hourly né latest
        if self._tipo_misura is None:
            utenze, err = await _call(self._client, self._client.get_utenze())
            if err is not None:
                raise err
            u = next((x for x in utenze if x.id == self._utenza_id), None)
            self._tipo_misura = u.tipo_misura if u else None
        if self._tipo_misura != "oraria":
            eventi_page, err = await _call(
                self._client, self._client.get_eventi(after=self._ultimo_evento_id)
            )
            if err is not None:
                raise err
            if eventi_page and eventi_page.items:
                self._ultimo_evento_id = eventi_page.next_cursor or eventi_page.items[-1].id
            return HourlyData(
                ultima=UltimaLettura(ora="", valore=0.0, fascia=None),
                oggi=[],
                eventi=list(eventi_page.items) if eventi_page else [],
                ultimo_evento_id=self._ultimo_evento_id,
            )
        ultima, err = await _call(
            self._client, self._client.get_ultima_lettura(self._utenza_id)
        )
        if err is not None:
            raise err
        page, err = await _call(
            self._client,
            self._client.get_letture(
                self._utenza_id, granularity="hourly", from_=f"{oggi}T00:00:00+01:00"
            ),
        )
        if err is not None:
            raise err
        # fallback: se hourly e' vuota e l'utenza non e' oraria, riprova con la
        # granularity corretta (tipicamente monthly)
        tipo = None
        if not page or not page.items:
            utenze, err = await _call(self._client, self._client.get_utenze())
            if err is None and utenze:
                u = next((x for x in utenze if x.id == self._utenza_id), None)
                tipo = u.tipo_misura if u else None
            fb = fallback_granularity(tipo, list(page.items) if page else [], "hourly")
            if fb:
                page, err = await _call(
                    self._client,
                    self._client.get_letture(
                        self._utenza_id, granularity=fb, from_=f"{oggi}T00:00:00+01:00"
                    ),
                )
                if err is not None:
                    raise err
        eventi_page, err = await _call(
            self._client, self._client.get_eventi(after=self._ultimo_evento_id)
        )
        if err is not None:
            raise err
        if eventi_page and eventi_page.items:
            self._ultimo_evento_id = eventi_page.next_cursor or eventi_page.items[-1].id
        return HourlyData(
            ultima=ultima,
            oggi=list(page.items) if page else [],
            eventi=list(eventi_page.items) if eventi_page else [],
            ultimo_evento_id=self._ultimo_evento_id,
        )


class DailyCoordinator(DataUpdateCoordinator[DailyData]):
    def __init__(self, hass: HomeAssistant, entry_data: dict) -> None:
        super().__init__(
            hass,
            LOGGER,
            name=f"{DOMAIN}_daily_{entry_data[CONF_UTENZA_ID]}",
            update_interval=SCAN_INTERVAL_DAILY,
        )
        self._client = build_client(hass, entry_data[CONF_TOKEN])
        self._utenza_id = entry_data[CONF_UTENZA_ID]
        self._updated_after: Optional[str] = None
        self._granularity: Optional[str] = None  # da tipo_misura reale
        self._utenza_aggiornato_al: Optional[str] = None
        self._utenza: Optional[object] = None

    async def _async_update_data(self) -> DailyData:
        mese = date.today().strftime("%Y-%m")
        if self._granularity is None:
            utenze, err = await _call(self._client, self._client.get_utenze())
            if err is not None:
                raise err
            self._utenza = next((u for u in utenze if u.id == self._utenza_id), None)
            tipo = self._utenza.tipo_misura if self._utenza else None
            self._granularity = granularity_for_tipo_misura(tipo)
            self._utenza_aggiornato_al = self._utenza.aggiornato_al if self._utenza else None
        daily_page, err = await _call(
            self._client,
            self._client.get_letture(
                self._utenza_id,
                granularity=self._granularity,
                updated_after=self._updated_after,
            ),
        )
        if err is not None:
            raise err
        spese, err = await _call(
            self._client, self._client.get_spese(self._utenza_id, from_=mese)
        )
        if err is not None:
            raise err
        prezzi, err = await _call(
            self._client, self._client.get_prezzi(self._utenza_id, mese=mese)
        )
        if err is not None:
            raise err
        costi, err = await _call(
            self._client, self._client.get_costi_fissi(self._utenza_id, mese=mese)
        )
        if err is not None:
            raise err
        if daily_page and daily_page.items:
            if self._granularity == "monthly":
                self._updated_after = max(l.mese for l in daily_page.items)
            else:
                self._updated_after = max(
                    parse_iso_utc(f"{l.giorno}T23:59:59+01:00").isoformat()
                    for l in daily_page.items
                )
        return DailyData(
            letture=list(daily_page.items) if daily_page else [],
            spese=spese,
            prezzi=prezzi,
            costi_fissi=costi,
            ultimo_aggiornamento=self._updated_after,
            utenza_aggiornato_al=self._utenza_aggiornato_al,
            utenza=self._utenza,
        )
