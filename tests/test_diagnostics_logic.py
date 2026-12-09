"""Test Fase 7: diagnostica senza token + qualità generale."""
from __future__ import annotations

import os

from custom_components.bolletterepublic.diagnostics_logic import (
    diagnostics_from_entry,
    redact,
)


def test_redact_rimuove_token():
    data = {"token": "abc123", "utenza_id": "IT001E00000000", "utente_id": "u-8f2a"}
    out = redact(data)
    assert out["token"] == "***"
    assert out["utenza_id"] == "IT001E00000000"
    assert "abc123" not in str(out)


def test_redact_ricorsivo():
    data = {
        "token": "segreto",
        "nested": {"Authorization": "Bearer x", "ok": 1},
        "lista": [{"password": "p"}, "pulito"],
    }
    out = redact(data)
    assert out["nested"]["Authorization"] == "***"
    assert out["lista"][0]["password"] == "***"
    assert out["lista"][1] == "pulito"


def test_diagnostics_from_entry_mai_il_token():
    entry = {"token": "Bearer segreto", "utenza_id": "X", "eventi_visti": ["a", "b"]}
    diag = diagnostics_from_entry(entry, extra={"version": "0.1.0"})
    assert diag["entry"]["token"] == "***"
    assert diag["entry"]["eventi_visti"] == ["a", "b"]
    assert diag["version"] == "0.1.0"
    assert "segreto" not in str(diag)


def test_manifest_e_hacs_coerenti():
    import json

    comp = os.path.join(
        os.path.dirname(__file__), "..", "custom_components",
        os.listdir(os.path.join(os.path.dirname(__file__), "..", "custom_components"))[0],
    )
    manifest = json.load(open(os.path.join(comp, "manifest.json")))
    hacs = json.load(open(os.path.join(comp, "..", "..", "hacs.json")))
    assert manifest["domain"] == "bolletterepublic"
    assert manifest["config_flow"] is True
    assert manifest["iot_class"] == "cloud_polling"
    assert hacs["name"]


def test_ogni_translation_key_ha_nome_entita():
    """Ogni translation_key di sensor/binary_sensor deve avere una traduzione."""
    import json
    import re

    comp = os.path.join(
        os.path.dirname(__file__), "..", "custom_components",
        os.listdir(os.path.join(os.path.dirname(__file__), "..", "custom_components"))[0],
    )
    strings = json.load(open(os.path.join(comp, "strings.json")))
    entity = strings.get("entity", {})

    for platform in ("sensor", "binary_sensor"):
        src = open(os.path.join(comp, f"{platform}.py")).read()
        keys = {k for k in re.findall(r'_attr_translation_key\s*=\s*[f]?"([^"]+)"', src) if "{" not in k}
        # chiavi dinamiche consumo_f1/f2/f3 (solo sensor)
        if platform == "sensor":
            for f in ("f1", "f2", "f3"):
                keys.add(f"consumo_{f}")
        for k in keys:
            assert k in entity.get(platform, {}), f"manca traduzione {platform}.{k}"
