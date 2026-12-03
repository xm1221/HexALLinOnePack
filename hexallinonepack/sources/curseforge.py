from __future__ import annotations

import os
from typing import Any
from urllib.parse import quote

from hexallinonepack.http_client import HttpClient
from hexallinonepack.models import Loader, ResolvedFile, Source

API = "https://api.curseforge.com/v1"


class CurseForgeClient:
    def __init__(self, http: HttpClient) -> None:
        self.http = http
        self.api_key = os.environ.get("CURSEFORGE_API_KEY", "").strip()
        self.available = bool(self.api_key)

    def _headers(self) -> dict[str, str]:
        return {"x-api-key": self.api_key}

    def get_mod_by_slug(self, slug: str) -> dict[str, Any] | None:
        if not self.available:
            return None
        url = f"{API}/mods/search?slug={quote(slug)}"
        try:
            data = self.http.get_json(url, headers=self._headers(), cache_key=f"cf:search:{slug}")
        except Exception:
            return None
        items = data.get("data") or []
        return items[0] if items else None

    def list_files(
        self,
        mod_id: int,
        *,
        loader: Loader,
        game_version: str,
    ) -> list[dict[str, Any]]:
        if not self.available:
            return []
        loader_type = 4 if loader == Loader.FABRIC else 1  # Fabric / Forge
        url = (
            f"{API}/mods/{mod_id}/files"
            f"?gameVersion={quote(game_version)}&modLoaderType={loader_type}&pageSize=50"
        )
        try:
            data = self.http.get_json(url, headers=self._headers(), cache_key=f"cf:files:{mod_id}:{loader.value}:{game_version}")
        except Exception:
            return []
        return data.get("data") or []

    def pick_best_file(
        self,
        mod: dict[str, Any],
        *,
        loader: Loader,
        game_version: str,
        blocked_versions: set[str],
    ) -> dict[str, Any] | None:
        files = self.list_files(mod["id"], loader=loader, game_version=game_version)
        files = [f for f in files if f.get("displayName") not in blocked_versions and f.get("fileName") not in blocked_versions]
        files.sort(key=lambda f: f.get("fileDate") or "", reverse=True)
        return files[0] if files else None

    def file_to_resolved(self, mod: dict[str, Any], file_info: dict[str, Any]) -> ResolvedFile:
        return ResolvedFile(
            project_id=str(mod["id"]),
            project_title=mod.get("name") or mod.get("slug") or str(mod["id"]),
            slug=mod.get("slug") or str(mod["id"]),
            version_id=str(file_info["id"]),
            version_number=file_info.get("displayName") or file_info.get("fileName") or "",
            filename=file_info.get("fileName") or "unknown.jar",
            download_url=file_info.get("downloadUrl") or "",
            sha1=(file_info.get("hashes") or [{}])[0].get("value") if isinstance(file_info.get("hashes"), list) else None,
            sha512=None,
            file_size=int(file_info.get("fileLength") or 0),
            source=Source.CF,
            license_id=None,
            license_name=None,
            loaders=[loader.value for loader in Loader if loader.value in (file_info.get("modLoaderTypes") or [])] or [Loader.FABRIC.value],
            game_versions=list(file_info.get("gameVersions") or []),
            env_client=None,
            env_server=None,
        )

    def get_dependencies(self, file_info: dict[str, Any]) -> list[dict[str, Any]]:
        deps = file_info.get("dependencies") or []
        return [d for d in deps if d.get("relationType") == 3]  # RequiredDependency