from __future__ import annotations

import re
from typing import Any

from hexallinonepack.http_client import HttpClient
from hexallinonepack.models import Loader, ResolvedFile, Source

JAR_RE = re.compile(r"\.jar$", re.I)


class GitHubReleasesClient:
    def __init__(self, http: HttpClient) -> None:
        self.http = http

    def get_latest_release_asset(
        self,
        repo: str,
        *,
        loader: Loader,
        game_version: str,
    ) -> dict[str, Any] | None:
        url = f"https://api.github.com/repos/{repo}/releases/latest"
        try:
            data = self.http.get_json(url, headers=HttpClient.github_headers(), cache_key=f"gh:release:{repo}:latest")
        except Exception:
            # try list releases
            url = f"https://api.github.com/repos/{repo}/releases"
            try:
                releases = self.http.get_json(url, headers=HttpClient.github_headers(), cache_key=f"gh:releases:{repo}")
            except Exception:
                return None
            data = releases[0] if releases else None
        if not data:
            return None
        assets = data.get("assets") or []
        jars = [a for a in assets if JAR_RE.search(a.get("name") or "")]
        if not jars:
            return None

        def score(name: str) -> int:
            n = name.lower()
            s = 0
            if loader.value in n:
                s += 10
            if game_version.replace(".", "") in n.replace(".", ""):
                s += 5
            if "dev" in n or "sources" in n:
                s -= 20
            return s

        jars.sort(key=lambda a: score(a.get("name") or ""), reverse=True)
        best = jars[0]
        return {
            "tag": data.get("tag_name") or "",
            "asset": best,
            "repo": repo,
        }

    def asset_to_resolved(self, meta: dict[str, Any]) -> ResolvedFile:
        asset = meta["asset"]
        repo = meta["repo"]
        slug = repo.split("/")[-1]
        return ResolvedFile(
            project_id=repo,
            project_title=slug,
            slug=slug,
            version_id=meta.get("tag") or asset.get("id") or "",
            version_number=meta.get("tag") or "",
            filename=asset.get("name") or "unknown.jar",
            download_url=asset.get("browser_download_url") or "",
            sha1=None,
            sha512=None,
            file_size=int(asset.get("size") or 0),
            source=Source.GH,
            license_id=None,
            license_name=None,
            loaders=[],
            game_versions=[],
            env_client=None,
            env_server=None,
        )