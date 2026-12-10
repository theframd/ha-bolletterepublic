"""Logica pura per l'import retroattivo (servizio import_storico + step nel flow).

L'import scrive nelle statistiche recorder con le DATE ORIGINALI: la Energy
Dashboard mostra subito lo storico, a differenza della history di HA che
parte solo dall'installazione.
"""
from __future__ import annotations

from datetime import date, timedelta
from typing import Tuple

from .gas_logic import valida_giorni_import


def build_import_range(giorni: int, oggi: date | None = None) -> Tuple[str, str]:
    """Range (from, to) ISO per il download retroattivo: [oggi-giorni, oggi]."""
    giorni = valida_giorni_import(giorni)
    oggi = oggi or date.today()
    da = oggi - timedelta(days=giorni)
    return f"{da.isoformat()}T00:00:00+01:00", f"{oggi.isoformat()}T23:59:59+01:00"


def should_import(tipo_misura: str | None, granularity: str) -> bool:
    """L'import ha senso solo per la granularity coerente con l'utenza."""
    from .data_logic import granularity_for_tipo_misura

    return granularity == granularity_for_tipo_misura(tipo_misura)
