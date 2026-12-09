"""Eccezioni di pyportale.

Mappatura dalla semantica degli errori del contratto (Problem Details,
RFC 9457):
- 401 token-invalid        -> AuthError (re-auth)
- 404 utenza-non-trovata   -> UtenzaNotFoundError (entry da disabilitare)
- 429 + Retry-After        -> RateLimitError (backoff)
- 5xx                      -> ApiError con retryable=True (retry)
"""
from __future__ import annotations

from typing import Any, Dict, Optional


class PyPortaleError(Exception):
    """Base per tutti gli errori della libreria."""

    def __init__(
        self,
        message: str,
        *,
        status: Optional[int] = None,
        problem: Optional[Dict[str, Any]] = None,
    ) -> None:
        super().__init__(message)
        self.status = status
        self.problem = problem or {}

    @property
    def problem_type(self) -> Optional[str]:
        return self.problem.get("type")


class AuthError(PyPortaleError):
    """401 token-invalid: il token va rigenerato (flusso di re-auth)."""


class UtenzaNotFoundError(PyPortaleError):
    """404 utenza-non-trovata: l'utenza non esiste più, entry da disabilitare."""


class RateLimitError(PyPortaleError):
    """429: too many requests. Contiene il valore di Retry-After in secondi."""

    def __init__(
        self,
        message: str = "Rate limit superato",
        *,
        retry_after: Optional[float] = None,
        **kwargs: Any,
    ) -> None:
        super().__init__(message, **kwargs)
        self.retry_after = retry_after


class ApiError(PyPortaleError):
    """Errore generico dell'API. retryable=True per i 5xx (da ritentare)."""

    def __init__(
        self,
        message: str,
        *,
        retryable: bool = False,
        **kwargs: Any,
    ) -> None:
        super().__init__(message, **kwargs)
        self.retryable = retryable
