"""Logica pura della Fase 5: gas in Smc (NIENTE conversione kWh).

L'unità naturale del gas dal portale e' Smc (standard cubic meter); la
Energy Dashboard non e' interessata: il dato resta in Smc end-to-end.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from typing import List, Sequence, Tuple

from .pyportale.models import LetturaGiornaliera, LetturaOraria

from .const import DOMAIN

# unita' Smc come arriva dal contratto (non si converte in kWh)
UNITA_GAS = "m³"  # Smc del contratto -> unita' HA valida per device_class gas (m³)

# limite del servizio import_storico (default 365 giorni, max 2 anni)
IMPORT_STORICO_DEFAULT_GIORNI = 365
IMPORT_STORICO_MAX_GIORNI = 730


def gas_statistic_id(utenza_id: str) -> str:
    """statistic_id per le statistiche gas in Smc (lowercase)."""
    return f"{DOMAIN}:consumo_gas_{utenza_id.lower()}"


def valida_giorni_import(giorni: int) -> int:
    """Valida il parametro `giorni` del servizio import_storico."""
    if not isinstance(giorni, int) or isinstance(giorni, bool):
        raise ValueError("giorni deve essere un intero")
    if not 1 <= giorni <= IMPORT_STORICO_MAX_GIORNI:
        raise ValueError(
            f"giorni deve essere tra 1 e {IMPORT_STORICO_MAX_GIORNI}"
        )
    return giorni


def range_import(giorni: int, oggi: date | None = None) -> Tuple[date, date]:
    """Range (from, to) dell'import storico: [oggi-giorni, oggi]."""
    giorni = valida_giorni_import(giorni)
    oggi = oggi or date.today()
    return oggi - timedelta(days=giorni), oggi


def filtra_letture_range(
    letture: Sequence[LetturaGiornaliera], da: date, a: date
) -> List[LetturaGiornaliera]:
    """Filtra le letture giornaliere nel range [da, a] (inclusi)."""
    return [l for l in letture if da.isoformat() <= l.giorno <= a.isoformat()]


def consumo_totale_smc(letture: Sequence[LetturaGiornaliera]) -> float:
    """Somma Smc della serie giornaliera gas."""
    return round(sum(l.valore for l in letture), 3)


@dataclass(frozen=True)
class GasStatRow:
    """Riga statistica gas in Smc (start come giorno locale)."""

    giorno: str  # YYYY-MM-DD
    state: float  # Smc del giorno
    sum: float  # cumulativa


def letture_gas_to_stat_rows(
    letture: Sequence[LetturaGiornaliera],
) -> List[GasStatRow]:
    ordinate = sorted(letture, key=lambda l: l.giorno)
    rows: List[GasStatRow] = []
    totale = 0.0
    for l in ordinate:
        totale += l.valore
        rows.append(GasStatRow(giorno=l.giorno, state=l.valore, sum=totale))
    return rows


def valida_coefficiente(coeff: float) -> float:
    """Valida il coefficiente di conversione Smc->kWh (override manuale)."""
    if isinstance(coeff, bool) or not isinstance(coeff, (int, float)):
        raise ValueError("coefficiente deve essere un numero")
    if not 5.0 <= coeff <= 15.0:
        raise ValueError("coefficiente fuori range realistico (5-15 kWh/Smc)")
    return float(coeff)


def smc_to_kwh(smc: float, coefficiente: float) -> float:
    """Conversione Smc -> kWh con coefficiente (contratto o override)."""
    return round(smc * valida_coefficiente(coefficiente), 3)


def kwh_statistic_id(utenza_id: str) -> str:
    """statistic_id per le statistiche gas in kWh (Energy Dashboard)."""
    return f"{DOMAIN}:consumo_gas_kwh_{utenza_id.lower()}"
