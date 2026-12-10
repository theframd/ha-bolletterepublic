"""Logica del config flow, isolata da Home Assistant per poterla testare
con le fixture JSON del contratto senza il pacchetto `homeassistant`.

`config_flow.py` e `__init__.py` sono wrapper sottili sopra queste funzioni.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List

import aiohttp

from .pyportale import BASE_URL, PyPortaleClient
from .pyportale.models import Profilo, Utenza

from .const import CONF_TOKEN, CONF_UTENZA_ID, CONF_UTENTE_ID


@dataclass(frozen=True)
class ValidationResult:
    """Risultato della validazione del token (endpoint 1 + 2)."""

    profilo: Profilo
    utenze: List[Utenza]


async def validate_token(
    session: aiohttp.ClientSession,
    token: str,
    base_url: str = BASE_URL,
) -> ValidationResult:
    """Valida il token con GET /me e recupera le utenze con GET /utenze.

    Solleva AuthError (401 token-invalid), ApiError (connettivita'/5xx),
    RateLimitError (429): il chiamante le mappa sugli errori del form.
    """
    client = PyPortaleClient(session, token, base_url)
    profilo = await client.get_me()
    utenze = await client.get_utenze()
    return ValidationResult(profilo=profilo, utenze=utenze)


def utenza_label(u: Utenza) -> str:
    """Etichetta leggibile per la checkbox di selezione (POD/PDR + operatore)."""
    codice = u.pod or u.pdr or u.id
    return f"{codice} - {u.operatore} ({u.unita or u.tipo})"


def entry_unique_id(utente_id: str, utenza_id: str) -> str:
    """Una config entry per utenza: unique_id = utente:utenza."""
    return f"{utente_id}:{utenza_id}"


def device_name(u: Utenza) -> str:
    """Nome device human-friendly: 'Elettricità <POD>' oppure 'Gas <PDR>'."""
    codice = u.pod or u.pdr or u.id
    tipo = "Gas" if u.is_gas else "Elettricità"
    return f"{tipo} {codice}"


def entry_title(u: Utenza) -> str:
    return device_name(u)


def build_entry_data(profilo: Profilo, u: Utenza, token: str) -> Dict[str, Any]:
    """Data della config entry per una singola utenza."""
    return {
        CONF_TOKEN: token,
        CONF_UTENTE_ID: profilo.utente_id,
        CONF_UTENZA_ID: u.id,
    }


def build_entries(
    profilo: Profilo,
    utenze_selezionate: List[Utenza],
    token: str,
) -> List[Dict[str, Any]]:
    """Costruisce una entry per ogni utenza selezionata.

    Ritorna una lista di dict con chiavi: unique_id, title, data.
    Un account con 2 utenze selezionate produce 2 entry (DoD Fase 2).
    """
    return [
        {
            "unique_id": entry_unique_id(profilo.utente_id, u.id),
            "title": entry_title(u),
            "data": build_entry_data(profilo, u, token),
        }
        for u in utenze_selezionate
    ]


async def check_utenza_exists(
    session: aiohttp.ClientSession,
    token: str,
    utenza_id: str,
    base_url: str = BASE_URL,
) -> None:
    """Verifica che l'utenza dell'entry esista ancora (setup entry).

    Solleva UtenzaNotFoundError (404 utenza-non-trovata) -> l'entry va
    disabilitata; AuthError (401) -> va avviato il flusso di re-auth.
    """
    client = PyPortaleClient(session, token, base_url)
    await client.get_ultima_lettura(utenza_id)
