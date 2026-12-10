"""Logica pura della Fase 3: sensori consumo e statistiche recorder.

Testabile senza Home Assistant. Le chiavi delle statistiche sono timestamp
UTC: il cambio ora legale non produce buchi né doppioni (ogni istante UTC
è univoco, gli offset +01:00/+02:00 dello stesso wall-clock autunnale dão
UTC distinti).
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from zoneinfo import ZoneInfo
from typing import Dict, List, Optional, Sequence, Tuple

from .pyportale.models import LetturaGiornaliera, LetturaOraria, UltimaLettura

from .const import DOMAIN

# Ritardo massimo del distributore prima che i dati siano considerati stantii
# (il contratto parla di 1-3 giorni di ritardo su `aggiornato_al`).
STALENESS_HOURS = 72


def statistic_id(utenza_id: str) -> str:
    """statistic_id per il recorder: deve essere lowercase."""
    return f"{DOMAIN}:consumo_{utenza_id.lower()}"


def parse_iso_utc(s: str) -> datetime:
    """ISO 8601 con offset -> datetime UTC.

    Solleva ValueError se manca l'offset (il contratto lo richiede sempre).
    """
    dt = datetime.fromisoformat(s)
    if dt.tzinfo is None:
        raise ValueError(f"timestamp senza offset: {s!r}")
    return dt.astimezone(timezone.utc)


@dataclass(frozen=True)
class StatRow:
    """Riga di statistica stile recorder: start UTC, state (kWh ora), sum cumulativa."""

    start: datetime  # UTC
    state: float
    sum: float


def letture_to_stat_rows(letture: Sequence[LetturaOraria]) -> List[StatRow]:
    """Converte letture orarie in righe con sum cumulativa (crescente)."""
    ordinate = sorted(letture, key=lambda l: parse_iso_utc(l.ora))
    rows: List[StatRow] = []
    totale = 0.0
    for l in ordinate:
        totale += l.valore
        rows.append(StatRow(start=parse_iso_utc(l.ora), state=l.valore, sum=totale))
    return rows


def merge_stat_rows(
    existing: Dict[datetime, float],
    new_rows: Sequence[StatRow],
) -> List[StatRow]:
    """Merge con gestione delle retro-correzioni.

    `existing` mappa start-UTC -> state gia' importato. Le letture nuove
    sovrascrivono lo state dello stesso istante (retro-correzione del
    distributore), poi la sum cumulativa viene ricalcolata sull'intera serie.
    Chiavi UTC univoche: niente doppioni.
    """
    states: Dict[datetime, float] = dict(existing)
    for row in new_rows:
        states[row.start] = row.state
    rows: List[StatRow] = []
    totale = 0.0
    for start in sorted(states):
        totale += states[start]
        rows.append(StatRow(start=start, state=states[start], sum=totale))
    return rows


def consumo_oggi(letture: Sequence[LetturaOraria], giorno: str) -> float:
    """Somma delle letture orarie del giorno locale (YYYY-MM-DD)."""
    return round(
        sum(
            l.valore
            for l in letture
            if datetime.fromisoformat(l.ora).date().isoformat() == giorno
        ),
        3,
    )


def ultima_lettura_attributes(
    ultima: UltimaLettura, letture_24h: Sequence[LetturaOraria]
) -> Dict[str, object]:
    """Attributi del sensore ultima_lettura: valore/fascia + ultime 24 ore."""
    return {
        "ora": ultima.ora,
        "fascia": ultima.fascia,
        "ultime_24_ore": [
            {
                "ora": getattr(l, "ora", None) or getattr(l, "giorno", None) or getattr(l, "mese", None),
                "valore": l.valore,
                "fascia": getattr(l, "fascia", None) or (l.fasce if hasattr(l, "fasce") else None),
            }
            for l in sorted(
                letture_24h,
                key=lambda x: getattr(x, "ora", None) or getattr(x, "giorno", None) or getattr(x, "mese", ""),
            )[-24:]
        ],
    }


def is_fresh(
    aggiornato_al: Optional[str],
    now: Optional[datetime] = None,
    max_age_hours: int = STALENESS_HOURS,
) -> bool:
    """Stato del binary_sensor 'aggiornamento': True se i dati sono recenti."""
    if not aggiornato_al:
        return False
    now = now or datetime.now(timezone.utc)
    return (now - parse_iso_utc(aggiornato_al)).total_seconds() <= max_age_hours * 3600


def consumo_totale(letture: Sequence) -> float:
    """Somma della serie (giornaliera o mensile: entrambi hanno .valore)."""
    return round(sum(l.valore for l in letture), 3)


# --------------------------------------------------------------------- #
#  Granularita' dinamica (tipo_misura reale: oraria/giornaliera/mensile) #
# --------------------------------------------------------------------- #

def granularity_for_tipo_misura(tipo_misura: Optional[str]) -> str:
    """Sceglie la granularity delle letture in base a tipo_misura dell'utenza."""
    return {"oraria": "hourly", "giornaliera": "daily"}.get(tipo_misura or "", "monthly")


def _stat_start_mese(mese: str) -> datetime:
    """Primo del mese in UTC (per le statistiche mensili)."""
    y, m = mese.split("-")
    return datetime(int(y), int(m), 1, tzinfo=timezone.utc)


def letture_mensili_to_stat_rows(letture) -> List[StatRow]:
    """Letture mensili -> righe statistiche (start = primo del mese UTC)."""
    rows: List[StatRow] = []
    totale = 0.0
    for l in sorted(letture, key=lambda x: x.mese):
        totale += l.valore
        rows.append(StatRow(start=_stat_start_mese(l.mese), state=l.valore, sum=totale))
    return rows


def ultimo_mese_consuntivato(letture: Sequence) -> Optional[object]:
    """Ultima voce della serie letture (giorno o mese), se presente."""
    if not letture:
        return None
    key = lambda l: getattr(l, "mese", None) or getattr(l, "giorno", "")
    return max(letture, key=key)


def entity_keys_for_utenza(is_gas: bool, fasce_abilitate: bool) -> set:
    """Quali sensori creare per il tipo di utenza.

    Elettricità: consumo_totale(kWh), ultimo_mese, fasce F1/F2/F3 (se abilitate).
    Gas: consumo_totale_smc(m³), consumo_totale_kwh, ultimo_mese.
    """
    keys = {"consumo_totale_smc" if is_gas else "consumo_totale", "ultimo_mese"}
    if is_gas:
        keys.add("consumo_totale_kwh")
    elif fasce_abilitate:
        keys.update({"consumo_f1", "consumo_f2", "consumo_f3"})
    return keys


def fallback_granularity(
    tipo_misura: Optional[str], hourly_items: Sequence, granularity_usata: str
) -> Optional[str]:
    """Se la serie richiesta torna vuota e l'utenza non e' di quel tipo,
    restituisce la granularity da ritentare (fallback), altrimenti None."""
    if granularity_usata == "hourly" and not hourly_items and tipo_misura != "oraria":
        return granularity_for_tipo_misura(tipo_misura)  # tipicamente "monthly"
    if granularity_usata == "daily" and not hourly_items and tipo_misura not in ("giornaliera", None):
        return granularity_for_tipo_misura(tipo_misura)
    return None

# --------------------------------------------------------------------- #
#  Distribuzione mensile -> statistiche GIORNALIERE (stima uniforme)   #
#  Il totale del mese viene distribuito uniformemente sui giorni del     #
#  mese; e' una STIMA dichiarata (la piattaforma non ha dati infra-     #
#  mensili). I timestamp sono in ora locale italiana (Europe/Rome),     #
#  quindi il cambio ora legale e' gestito correttamente.                #
# --------------------------------------------------------------------- #

LOCAL_TZ = ZoneInfo("Europe/Rome")


def giorni_nel_mese(mese: str) -> int:
    """Numero di giorni del mese 'YYYY-MM'."""
    y, m = (int(x) for x in mese.split("-"))
    if m == 12:
        return (datetime(y + 1, 1, 1) - datetime(y, 12, 1)).days
    return (datetime(y, m + 1, 1) - datetime(y, m, 1)).days


def distribuisci_mese_su_giorni(mese: str, valore: float) -> List[Tuple[datetime, float]]:
    """Distribuisce uniformemente il totale mensile sui giorni (stima)."""
    n = giorni_nel_mese(mese)
    giornaliero = round(valore / n, 4)
    y, m = (int(x) for x in mese.split("-"))
    return [
        (datetime(y, m, d, 0, 0, tzinfo=LOCAL_TZ), giornaliero)
        for d in range(1, n + 1)
    ]


def letture_mensili_to_daily_stat_rows(letture) -> List[StatRow]:
    """Letture mensili -> righe statistiche GIORNALIERE con sum cumulativa."""
    rows: List[StatRow] = []
    totale = 0.0
    for l in sorted(letture, key=lambda x: x.mese):
        for start, val in distribuisci_mese_su_giorni(l.mese, l.valore):
            totale += val
            rows.append(StatRow(start=start.astimezone(timezone.utc), state=val, sum=round(totale, 4)))
    return rows
