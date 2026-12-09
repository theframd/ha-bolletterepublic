"""Logica pura della Fase 6: eventi /eventi, dedup, riparazioni.

Consegna at-least-once dal portale: dedup per id + cursore `after`
persistito. Testabile senza Home Assistant.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Optional, Sequence, Set

from .pyportale import filtra_eventi_nuovi
from .pyportale.models import Evento

from .const import DOMAIN

EVENTO_RISPARMIO = f"{DOMAIN}_risparmio_trovato"
EVENTO_ERRORE_PAGAMENTI = f"{DOMAIN}_errore_pagamenti"


@dataclass(frozen=True)
class EventoRisparmio:
    evento_id: str
    utenza_id: Optional[str]
    risparmio_annuo: float
    risparmio_mensile: float
    operatore_proposto: Optional[str]
    validita_offerta: Optional[str]


@dataclass(frozen=True)
class EventoErrorePagamenti:
    evento_id: str
    utenza_id: Optional[str]
    bolletta_id: Optional[str]
    tipo_errore: Optional[str]
    importo: Optional[float]
    descrizione: Optional[str]
    risolto: bool


def evento_ha_name(tipo: str) -> str:
    """Nome evento Home Assistant per il tipo del portale."""
    return f"{DOMAIN}_{tipo}"


def classifica(evento: Evento):
    """Smista un evento nei modelli tipizzati (None se tipo sconosciuto)."""
    if evento.tipo == "risparmio_trovato":
        return EventoRisparmio(
            evento_id=evento.id,
            utenza_id=evento.utenza_id,
            risparmio_annuo=float(evento.dati.get("valore_risparmio_annuo", 0.0)),
            risparmio_mensile=float(evento.dati.get("valore_risparmio_mensile", 0.0)),
            operatore_proposto=evento.dati.get("operatore_proposto"),
            validita_offerta=evento.dati.get("validita_offerta"),
        )
    if evento.tipo == "errore_pagamenti":
        return EventoErrorePagamenti(
            evento_id=evento.id,
            utenza_id=evento.utenza_id,
            bolletta_id=evento.dati.get("bolletta_id"),
            tipo_errore=evento.dati.get("tipo_errore"),
            importo=evento.dati.get("importo"),
            descrizione=evento.dati.get("descrizione"),
            risolto=bool(evento.dati.get("risolto", False)),
        )
    return None


def dedup_e_aggiorna_cursore(
    nuovi: Sequence[Evento], ids_visti: Set[str], ultimo_cursore: Optional[str]
) -> tuple[List[Evento], Set[str], Optional[str]]:
    """Dedup at-least-once: ritorna (eventi davvero nuovi, set aggiornato, cursore).

    Il cursore avanza all'ultimo id della pagina (next_cursor del portale).
    """
    filtrati = filtra_eventi_nuovi(list(nuovi), ids_visti)
    visti = set(ids_visti) | {e.id for e in filtrati}
    cursore = nuovi[-1].id if nuovi else ultimo_cursore
    return filtrati, visti, cursore


def errori_pagamenti_aperti(eventi: Sequence[Evento], utenza_id: str) -> List[EventoErrorePagamenti]:
    """Errori di pagamento NON risolti per l'utenza (per binary_sensor e repairs)."""
    aperti: List[EventoErrorePagamenti] = []
    visti_bollette: Set[str] = set()
    # un evento risolto con stesso bolletta_id chiude quello aperto
    risolti = {
        e.dati.get("bolletta_id")
        for e in eventi
        if e.tipo == "errore_pagamenti" and e.dati.get("risolto")
    }
    for e in eventi:
        c = classifica(e)
        if (
            isinstance(c, EventoErrorePagamenti)
            and c.utenza_id == utenza_id
            and not c.risolto
            and c.bolletta_id not in risolti
            and c.bolletta_id not in visti_bollette
        ):
            aperti.append(c)
            visti_bollette.add(c.bolletta_id)
    return aperti


def repairs_issue_id(bolletta_id: Optional[str]) -> str:
    """Id dell'issue in Riparazioni per un errore pagamenti aperto."""
    return f"{DOMAIN}_errore_pagamenti_{bolletta_id}"


def ultimo_risparmio(eventi: Sequence[Evento], utenza_id: str) -> Optional[EventoRisparmio]:
    """Ultimo evento risparmio_trovato per l'utenza (per sensor.ultimo_risparmio)."""
    candidates = [
        c for c in (classifica(e) for e in eventi)
        if isinstance(c, EventoRisparmio) and c.utenza_id == utenza_id
    ]
    return candidates[-1] if candidates else None
