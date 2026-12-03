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
        # Prefer release, then beta, then alpha; within each, newest date_published
        channel_rank = {"release": 0, "beta": 1, "alpha": 2}

        def sort_key(v: dict[str, Any]) -> tuple[int, str]:
            ch = channel_rank.get(v.get("version_type") or "release", 9)
            return (ch, v.get("date_published") or "")

        versions.sort(key=sort_key, reverse=True)
        return versions[0] if versions else None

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