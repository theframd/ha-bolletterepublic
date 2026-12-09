"""pyportale - client async per le API home-automation v1 del portale."""
from .client import BASE_URL, NOT_MODIFIED, PyPortaleClient, filtra_eventi_nuovi
from .exceptions import (
    ApiError,
    AuthError,
    PyPortaleError,
    RateLimitError,
    UtenzaNotFoundError,
)
from .models import (
    CostiFissi,
    Evento,
    Fattura,
    LetturaGiornaliera,
    LetturaMensile,
    LetturaOraria,
    Page,
    Prezzi,
    Profilo,
    SerieSpese,
    SpesaMese,
    UltimaLettura,
    Utenza,
    VoceCosto,
)

__version__ = "0.1.0"

__all__ = [
    "BASE_URL",
    "NOT_MODIFIED",
    "PyPortaleClient",
    "filtra_eventi_nuovi",
    "PyPortaleError",
    "AuthError",
    "UtenzaNotFoundError",
    "RateLimitError",
    "ApiError",
    "Profilo",
    "Utenza",
    "LetturaOraria",
    "LetturaGiornaliera",
    "LetturaMensile",
    "UltimaLettura",
    "SerieSpese",
    "SpesaMese",
    "Prezzi",
    "CostiFissi",
    "VoceCosto",
    "Fattura",
    "Evento",
    "Page",
]
