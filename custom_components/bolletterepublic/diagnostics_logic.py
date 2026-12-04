"""Logica pura della Fase 7: diagnostica (redaction del token).

La diagnostica deve MAI includere il Bearer token.
"""
from __future__ import annotations

from typing import Any, Dict

SENSITIVE_KEYS = {"token", "authorization", "password", "secret"}


def redact(value: Any) -> Any:
    """Rimuove ricorsivamente le chiavi sensibili da dict/liste."""
    if isinstance(value, dict):
        return {
            k: ("***" if str(k).lower() in SENSITIVE_KEYS else redact(v))
            for k, v in value.items()
        }
    if isinstance(value, list):
        return [redact(v) for v in value]
    return value


def diagnostics_from_entry(entry_data: Dict[str, Any], extra: Dict[str, Any] | None = None) -> Dict[str, Any]:
    """Payload diagnostica della config entry: dati entry redatti + extra."""
    out = {"entry": redact(dict(entry_data))}
    if extra:
        out.update(redact(extra))
    return out
