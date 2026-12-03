from __future__ import annotations

import hashlib
import json
import zipfile
from pathlib import Path
from typing import Any

from hexallinonepack.models import BuildResult, Loader


def _hash_sha512(data: bytes) -> str:
    return hashlib.sha512(data).hexdigest()


def build_mrpack(
    result: BuildResult,
    *,
    name: str,
    version_id: str,
    summary: str,
    output_path: Path,
    loader_version: str,
    download_jars: bool = False,
    http_download=None,
) -> dict[str, Any]:
    index: dict[str, Any] = {
        "formatVersion": 1,
        "game": "minecraft",
        "versionId": version_id,
        "name": name,
        "summary": summary,
        "files": [],
        "dependencies": dict(result.dependencies),
    }

    if result.loader == Loader.FABRIC:
        index["dependencies"]["fabric-loader"] = loader_version
    elif result.loader == Loader.FORGE:
        index["dependencies"]["forge"] = loader_version

    overrides_root = Path("overrides")
    mods_dir = overrides_root / "mods"
    mods_dir.mkdir(parents=True, exist_ok=True)

    for rf in result.files:
        entry: dict[str, Any] = {
            "path": f"overrides/mods/{rf.filename}",
            "hashes": {},
            "env": {
                "client": rf.env_client or "required",
                "server": rf.env_server or "required",
            },
            "downloads": [rf.download_url] if rf.download_url else [],
            "fileSize": rf.file_size,
        }
        if rf.sha1:
            entry["hashes"]["sha1"] = rf.sha1
        if rf.sha512:
            entry["hashes"]["sha512"] = rf.sha512

        if download_jars and rf.download_url and http_download:
            dest = mods_dir / rf.filename
            if not dest.is_file():
                data = http_download(rf.download_url)
                dest.write_bytes(data)
                if not rf.sha512:
                    entry["hashes"]["sha512"] = _hash_sha512(data)
                if not rf.sha1:
                    entry["hashes"]["sha1"] = hashlib.sha1(data).hexdigest()

        index["files"].append(entry)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(output_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("modrinth.index.json", json.dumps(index, indent=2))
        if mods_dir.is_dir():
            for jar in mods_dir.glob("*.jar"):
                zf.write(jar, arcname=f"overrides/mods/{jar.name}")

    return index