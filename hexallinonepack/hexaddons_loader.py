from __future__ import annotations

import re
from urllib.parse import urlparse

from hexallinonepack.http_client import HttpClient
from hexallinonepack.models import AddonEntry

MR_SLUG_RE = re.compile(r"modrinth\.com/(?:mod|project)/([^/?#]+)")
CF_SLUG_RE = re.compile(r"curseforge\.com/minecraft/mc-mods/([^/?#]+)")
GH_REPO_RE = re.compile(r"github\.com/([^/]+/[^/?#]+)")


def _slug_from_url(url: str | None, pattern: re.Pattern[str]) -> str | None:
    if not url:
        return None
    m = pattern.search(url)
    return m.group(1).strip("/") if m else None


def _normalize_mc_versions(raw: list[str] | None) -> list[str] | None:
    if not raw:
        return None
    out = []
    for v in raw:
        v = v.replace("-", ".")
        if re.fullmatch(r"\d+\.\d+(\.\d+)?", v):
            out.append(v if v.count(".") == 2 else f"{v}.0")
    return out or None


def parse_addon(raw: dict) -> AddonEntry:
    mr = raw.get("mr") or raw.get("modrinth_slug")
    cf = raw.get("cf") or raw.get("curseforge_slug")
    gh = raw.get("gh") or raw.get("github")
    if isinstance(mr, dict):
        mr = mr.get("slug")
    if isinstance(cf, dict):
        cf = cf.get("slug")
    if isinstance(gh, dict):
        gh = gh.get("repo")

    modrinth_url = raw.get("modrinth_url")
    curseforge_url = raw.get("curseforge_url")
    source_url = raw.get("source_url")

    modrinth_slug = mr or _slug_from_url(modrinth_url, MR_SLUG_RE)
    curseforge_slug = cf or _slug_from_url(curseforge_url, CF_SLUG_RE)
    github_repo = gh or _slug_from_url(source_url, GH_REPO_RE)

    platforms = raw.get("platforms")
    if platforms:
        platforms = [p.lower() for p in platforms]

    return AddonEntry(
        name=raw.get("name") or "unknown",
        addon_type=(raw.get("type") or "addon").lower(),
        modrinth_slug=modrinth_slug,
        curseforge_slug=curseforge_slug,
        github_repo=github_repo,
        platforms=platforms,
        game_versions=_normalize_mc_versions(raw.get("game_versions")),
        minor=bool(raw.get("minor")),
        raw=raw,
    )


def fetch_hexaddons(http: HttpClient, url: str) -> list[AddonEntry]:
    data = http.get_json(url, cache_key=f"hexaddons:{url}")
    if not isinstance(data, list):
        raise ValueError("hexaddons.json must be a JSON array")
    return [parse_addon(item) for item in data]


def filter_addons(
    entries: list[AddonEntry],
    *,
    include_interop: bool,
    include_minor_interop: bool,
    target_loader: str,
    mc_version: str,
) -> list[AddonEntry]:
    selected: list[AddonEntry] = []
    for e in entries:
        if e.addon_type == "interop":
            if not include_interop:
                continue
            if e.minor and not include_minor_interop:
                continue
        if e.platforms and target_loader not in e.platforms:
            continue
        if e.game_versions and mc_version not in e.game_versions:
            continue
        selected.append(e)
    return selected


def addon_seed_slugs(entry: AddonEntry) -> list[tuple[str, str]]:
    """Return (source_kind, identifier) seeds."""
    seeds: list[tuple[str, str]] = []
    if entry.modrinth_slug:
        seeds.append(("mr", entry.modrinth_slug))
    if entry.curseforge_slug:
        seeds.append(("cf", entry.curseforge_slug))
    if entry.github_repo:
        seeds.append(("gh", entry.github_repo))
    return seeds