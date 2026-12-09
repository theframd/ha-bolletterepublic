"""Modelli dati di pyportale.

I campi rispecchiano i payload della sezione 1 del contratto condiviso.
Le date restano stringhe ISO 8601 con offset (es. 2026-12-04T00:00:00+01:00):
il parsing in datetime avviene a valle, nel layer Home Assistant.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, Generic, List, Optional, TypeVar

T = TypeVar("T")


@dataclass(frozen=True)
class Page(Generic[T]):
    """Pagina di risultati con cursore per la paginazione (next_cursor)."""

    items: List[T]
    next_cursor: Optional[str] = None

    def __iter__(self):
        return iter(self.items)

    def __len__(self) -> int:
        return len(self.items)


@dataclass(frozen=True)
class Profilo:
    """GET /me"""

    utente_id: str
    email: str
    utenze_count: int


@dataclass(frozen=True)
class Utenza:
    """GET /utenze - una utenza (luce con POD o gas con PDR)."""

    id: str
    tipo: str  # "elettrica" | "gas"
    operatore: str
    aggiornato_al: Optional[str] = None
    pod: Optional[str] = None
    pdr: Optional[str] = None
    fasce_abilitate: bool = False
    tipo_misura: Optional[str] = None  # "oraria" | "giornaliera"
    unita: Optional[str] = None  # "kWh" | "Smc"
    coefficiente_conversione_kwh: Optional[float] = None  # obbligatorio per il gas

    @property
    def is_gas(self) -> bool:
        return self.tipo == "gas"


@dataclass(frozen=True)
class LetturaOraria:
    """granularity=hourly"""

    ora: str
    valore: float
    fascia: Optional[str] = None  # F1 | F2 | F3
    aggiornato_al: Optional[str] = None


@dataclass(frozen=True)
class LetturaGiornaliera:
    """granularity=daily"""

    giorno: str  # "2026-11-01"
    valore: float
    fasce: Dict[str, float] = field(default_factory=dict)  # {"F1": ..., "F2": ..., "F3": ...}


@dataclass(frozen=True)
class LetturaMensile:
    """granularity=monthly"""

    mese: str  # "2026-11"
    valore: float
    fasce: Dict[str, float] = field(default_factory=dict)


Lettura = Any  # LetturaOraria | LetturaGiornaliera | LetturaMensile


@dataclass(frozen=True)
class UltimaLettura:
    """GET /utenze/{id}/letture/latest"""

    ora: str
    valore: float
    fascia: Optional[str] = None


@dataclass(frozen=True)
class SpesaMese:
    """Un mese della serie GET /utenze/{id}/spese."""

    mese: str  # "2026-10"
    spesa_totale: float
    materia_energia: Optional[float] = None
    costi_fissi: Optional[float] = None
    in_corso: bool = False  # True sul mese non consuntivato (spesa progressiva)


@dataclass(frozen=True)
class SerieSpese:
    """GET /utenze/{id}/spese"""

    valuta: str  # "EUR"
    mesi: List[SpesaMese]


@dataclass(frozen=True)
class Prezzi:
    """GET /utenze/{id}/prezzi - monoraria oppure a bande F1/F2/F3."""

    mese: str
    unita_misura: str  # "EUR/kWh" | "EUR/Smc"
    tipo_tariffa: str  # "monoraria" | "a_bande"
    prezzi: Dict[str, float]  # {"monoraria": 0.1423} oppure {"F1": ..., "F2": ..., "F3": ...}


@dataclass(frozen=True)
class VoceCosto:
    descrizione: str
    importo: float


@dataclass(frozen=True)
class CostiFissi:
    """GET /utenze/{id}/costi-fissi"""

    mese: str
    totale_mensile: float
    voci: List[VoceCosto] = field(default_factory=list)


@dataclass(frozen=True)
class Fattura:
    """GET /utenze/{id}/fatture (opzionale)"""

    id: str
    mese: str
    importo: float
    stato: str  # es. "pagata", "da_pagare", "insoluta"


@dataclass(frozen=True)
class Evento:
    """GET /eventi - consegna at-least-once, deduplicazione per id.

    I campi specifici del tipo di evento (valore_risparmio_annuo,
    bolletta_id, risolto, ...) vanno in `dati`.
    """

    id: str
    tipo: str  # "risparmio_trovato" | "errore_pagamenti" | ...
    created_at: str
    utenza_id: Optional[str] = None
    dati: Dict[str, Any] = field(default_factory=dict)

    def __getattr__(self, name: str) -> Any:
        # accesso comodo ai campi specifici del tipo: evento.risolto, evento.bolletta_id
        try:
            return self.dati[name]
        except KeyError:
            raise AttributeError(name)
