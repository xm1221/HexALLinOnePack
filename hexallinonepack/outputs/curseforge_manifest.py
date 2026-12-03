from __future__ import annotations

import json
import zipfile
from pathlib import Path

from hexallinonepack.models import BuildResult, Loader


def build_curseforge_zip(
    result: BuildResult,
    *,
    name: str,
    version: str,
    output_path: Path,
    minecraft_version: str,
    loader_version: str,
) -> None:
    """Minimal manifest.zip compatible with CurseForge import (URL-based files)."""
    manifest = {
        "minecraft": {
            "version": minecraft_version,
            "modLoaders": [
                {
                    "id": f"{result.loader.value}-{loader_version}",
                    "primary": True,
                }
            ],
        },
        "manifestType": "minecraftModpack",
        "manifestVersion": 1,
        "name": name,
        "version": version,
        "author": "HexALLinOnePack",
        "files": [],
    }

    for rf in result.files:
        if rf.source.value == "cf" and rf.project_id.isdigit():
            manifest["files"].append(
                {
                    "projectID": int(rf.project_id),
                    "fileID": int(rf.version_id) if rf.version_id.isdigit() else 0,
                    "required": True,
                }
            )
        elif rf.source.value == "mr":
            # CurseForge doesn't ingest Modrinth IDs; store sidecar metadata only
            pass

    output_path.parent.mkdir(parents=True, exist_ok=True)
    sidecar = {
        "modrinth_style_files": [
            {
                "title": rf.project_title,
                "version": rf.version_number,
                "url": rf.download_url,
                "filename": rf.filename,
            }
            for rf in result.files
        ]
    }
    with zipfile.ZipFile(output_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("manifest.json", json.dumps(manifest, indent=2))
        zf.writestr("hexallinonepack-url-index.json", json.dumps(sidecar, indent=2))