"""Wrapper del client pyportale legato alla sessione aiohttp di HA."""
from __future__ import annotations

from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .pyportale import PyPortaleClient

from .const import BASE_URL, CONF_TOKEN


def build_client(hass: HomeAssistant, token: str) -> PyPortaleClient:
    """Costruisce PyPortaleClient sulla ClientSession condivisa di HA."""
    return PyPortaleClient(async_get_clientsession(hass), token, BASE_URL)


def client_from_entry(hass: HomeAssistant, entry_data: dict) -> PyPortaleClient:
    return build_client(hass, entry_data[CONF_TOKEN])
