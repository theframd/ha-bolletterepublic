"""Logica pura della Fase 4: entità economiche ed Energy Dashboard completa.

Testabile senza Home Assistant. DoD: il costo mensile mostrato dalla Energy
Dashboard coincide con spesa_totale del mese consuntivato dell'endpoint 5.
"""
from __future__ import annotations

from typing import Dict, Optional, Sequence

from .pyportale.models import (
    CostiFissi,
    LetturaGiornaliera,
    Prezzi,
    SerieSpese,
    SpesaMese,
    Utenza,
)

FASCE = ("F1", "F2", "F3")


def mese_corrente(serie: Optional[SerieSpese], mese: str) -> Optional[SpesaMese]:
    """Il mese richiesto dalla serie spese; None se non presente."""
    if serie is None:
        return None
    for m in serie.mesi:
        if m.mese == mese:
            return m
    return None


def spesa_mese_corrente(serie: Optional[SerieSpese], mese: str) -> Optional[float]:
    """Spesa del mese: consuntivata o progressiva se in_corso."""
    m = mese_corrente(serie, mese)
    return m.spesa_totale if m else None


def is_spesa_progressiva(serie: Optional[SerieSpese], mese: str) -> bool:
    """True se il mese e' in_corso (non consuntivato)."""
    m = mese_corrente(serie, mese)
    return bool(m and m.in_corso)


def prezzo_attuale(prezzi: Optional[Prezzi], fascia: Optional[str] = None) -> Optional[float]:
    """Prezzo €/kWh attuale: monoraria oppure della fascia richiesta."""
    if prezzi is None:
        return None
    if prezzi.tipo_tariffa == "monoraria":
        return prezzi.prezzi.get("monoraria")
    if fascia is None:
        return None
    return prezzi.prezzi.get(fascia)


def costo_fisso_mese(costi: Optional[CostiFissi]) -> Optional[float]:
    return costi.totale_mensile if costi else None


def consumo_per_fascia(letture: Sequence[LetturaGiornaliera]) -> Dict[str, float]:
    """Somma kWh per fascia F1/F2/F3 sulla serie giornaliera."""
    out = {f: 0.0 for f in FASCE}
    for l in letture:
        for f, v in (l.fasce or {}).items():
            if f in out:
                out[f] += v
    return {f: round(v, 3) for f, v in out.items()}


def operatore_attuale(utenza: Optional[Utenza]) -> Optional[str]:
    return utenza.operatore if utenza else None


def costo_mese_da_statistiche(
    consumo_fasce: Dict[str, float], prezzi: Optional[Prezzi]
) -> Optional[float]:
    """Costo energia del mese = somma(kWh_fascia * prezzo_fascia).

    Deve coincidere con materia_energia dell'endpoint 5 (coerenza Energy
    Dashboard con il portale).
    """
    if prezzi is None:
        return None
    totale = 0.0
    if prezzi.tipo_tariffa == "monoraria":
        p = prezzi.prezzi.get("monoraria", 0.0)
        totale = sum(consumo_fasce.values()) * p
    else:
        for f, kwh in consumo_fasce.items():
            totale += kwh * prezzi.prezzi.get(f, 0.0)
    return round(totale, 2)
