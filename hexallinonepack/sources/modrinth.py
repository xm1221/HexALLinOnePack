from __future__ import annotations

import json
from typing import Any
from urllib.parse import quote

from hexallinonepack.http_client import HttpClient
from hexallinonepack.models import Loader, ResolvedFile, Source

API = "https://api.modrinth.com/v2"


class ModrinthClient:
    def __init__(self, http: HttpClient) -> None:
        self.http = http

    def get_project(self, slug_or_id: str) -> dict[str, Any]:
        return self.http.get_json(
            f"{API}/project/{quote(slug_or_id, safe='')}",
            cache_key=f"mr:project:{slug_or_id}",
        )

    def get_version(self, version_id: str) -> dict[str, Any]:
        return self.http.get_json(
            f"{API}/version/{quote(version_id, safe='')}",
            cache_key=f"mr:version:{version_id}",
        )

    def list_versions(
        self,
        project_id: str,
        *,
        loader: Loader,
        game_version: str,
    ) -> list[dict[str, Any]]:
        loaders = json.dumps([loader.value])
        versions = json.dumps([game_version])
        url = (
            f"{API}/project/{quote(project_id, safe='')}/version"
            f"?loaders={quote(loaders)}&game_versions={quote(versions)}"
        )
        data = self.http.get_json(url, cache_key=f"mr:versions:{project_id}:{loader.value}:{game_version}")
        return data if isinstance(data, list) else []

    def pick_best_version(
        self,
        project: dict[str, Any],
        *,
        loader: Loader,
        game_version: str,
        blocked_versions: set[str],
    ) -> dict[str, Any] | None:
        versions = self.list_versions(project["id"], loader=loader, game_version=game_version)
        versions = [v for v in versions if v.get("version_number") not in blocked_versions]
        if not versions:
            return None
        channel_rank = {"release": 0, "beta": 1, "alpha": 2}

        def channel(v: dict[str, Any]) -> int:
            return channel_rank.get(v.get("version_type") or "release", 9)

        best_channel = min(channel(v) for v in versions)
        pool = [v for v in versions if channel(v) == best_channel]
        pool.sort(key=lambda v: v.get("date_published") or "", reverse=True)
        return pool[0]

    def version_to_file(
        self,
        project: dict[str, Any],
        version: dict[str, Any],
    ) -> ResolvedFile | None:
        files = version.get("files") or []
        primary = next((f for f in files if f.get("primary")), None) or (files[0] if files else None)
        if not primary:
            return None
        hashes = primary.get("hashes") or {}
        env = version.get("env") or primary.get("env") or {}
        return ResolvedFile(
            project_id=project["id"],
            project_title=project.get("title") or project.get("slug") or project["id"],
            slug=project.get("slug") or project["id"],
            version_id=version["id"],
            version_number=version.get("version_number") or "",
            filename=primary.get("filename") or "unknown.jar",
            download_url=primary.get("url") or "",
            sha1=hashes.get("sha1"),
            sha512=hashes.get("sha512"),
            file_size=int(primary.get("size") or 0),
            source=Source.MR,
            license_id=(project.get("license") or {}).get("id") if isinstance(project.get("license"), dict) else project.get("license"),
            license_name=(project.get("license") or {}).get("name") if isinstance(project.get("license"), dict) else None,
            loaders=list(version.get("loaders") or []),
            game_versions=list(version.get("game_versions") or []),
            env_client=env.get("client"),
            env_server=env.get("server"),
        )

    def get_dependencies(self, version: dict[str, Any]) -> list[dict[str, Any]]:
        return [d for d in (version.get("dependencies") or []) if d.get("dependency_type") == "required"]

    def search_project_slug_by_mod_id(self, mod_id: str) -> str | None:
        """Best-effort map Fabric mod id -> Modrinth slug."""
        q = quote(mod_id, safe="")
        try:
            data = self.http.get_json(
                f"{API}/search?limit=5&query={q}",
                cache_key=f"mr:search:{mod_id}",
            )
        except Exception:
            return None
        hits = data.get("hits") or []
        mod_l = mod_id.lower().replace("_", "-")
        for hit in hits:
            slug = (hit.get("slug") or "").lower()
            if slug == mod_l or slug.replace("-", "") == mod_l.replace("-", ""):
                return hit.get("slug")
        return hits[0].get("slug") if hits else None