from __future__ import annotations

import io
import json
import zipfile
from typing import Any

SKIP_DEPENDS = frozenset(
    {
        "minecraft",
        "java",
        "fabricloader",
        "fabric",
        "forge",
        "fabric-api",
        "fabric-language-kotlin",
        "cloth-config",
        "cloth-config2",
    }
)


def read_fabric_mod_json(jar_bytes: bytes) -> dict[str, Any] | None:
    try:
        with zipfile.ZipFile(io.BytesIO(jar_bytes)) as zf:
            name = next((n for n in zf.namelist() if n.endswith("fabric.mod.json")), None)
            if not name:
                return None
            return json.loads(zf.read(name))
    except (zipfile.BadZipFile, json.JSONDecodeError, KeyError):
        return None


def required_mod_ids_from_jar(jar_bytes: bytes) -> list[str]:
    """Return Fabric mod IDs from depends/recommends that look required (no optional marker)."""
    meta = read_fabric_mod_json(jar_bytes)
    if not meta:
        return []
    depends: dict[str, str] = meta.get("depends") or {}
    out: list[str] = []
    for mod_id, spec in depends.items():
        if mod_id.lower() in SKIP_DEPENDS:
            continue
        if isinstance(spec, str) and "optional" in spec.lower():
            continue
        out.append(mod_id)
    return out