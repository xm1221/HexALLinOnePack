from __future__ import annotations

from dataclasses import dataclass
from typing import Iterator
from urllib.parse import urljoin, urlparse

# Rules from https://bmclapidoc.bangbang93.com/ (BMCLAPI v3 layout)
BMCL_RULES: list[tuple[str, str]] = [
    ("https://piston-meta.mojang.com/", "/"),
    ("https://launchermeta.mojang.com/", "/"),
    ("https://piston-data.mojang.com/", "/"),
    ("https://launcher.mojang.com/", "/"),
    ("https://libraries.minecraft.net/", "/maven/"),
    ("https://resources.download.minecraft.net/", "/assets/"),
    ("https://maven.minecraftforge.net/", "/maven/"),
    ("https://files.minecraftforge.net/maven/", "/maven/"),
    ("https://maven.neoforged.net/releases/", "/maven/"),
    ("https://meta.fabricmc.net/", "/fabric-meta/"),
    ("https://maven.fabricmc.net/", "/maven/"),
    ("http://files.minecraftforge.net/", "/"),
]


@dataclass
class MirrorConfig:
    enabled: bool
    base_url: str
    modrinth_api_alt: str | None
    curseforge_api_alt: str | None
    cdn_alt: str | None
    enable_mod_api_fallback: bool
    enable_cdn_fallback: bool

    @classmethod
    def from_config(cls, cfg: dict) -> "MirrorConfig":
        bmcl = cfg.get("mirrors", {}).get("bmcl", {})
        alt = cfg.get("mirrors", {}).get("mod_platform", {})
        return cls(
            enabled=bool(bmcl.get("enabled", True)),
            base_url=(bmcl.get("base_url") or "https://bmclapi2.bangbang93.com").rstrip("/"),
            modrinth_api_alt=alt.get("modrinth_api"),
            curseforge_api_alt=alt.get("curseforge_api"),
            cdn_alt=(alt.get("cdn") or "").rstrip("/") or None,
            enable_mod_api_fallback=bool(alt.get("enable_api_fallback", True)),
            enable_cdn_fallback=bool(alt.get("enable_cdn_fallback", True)),
        )


def bmcl_mirror_url(url: str, base_url: str) -> str | None:
    for prefix, path in BMCL_RULES:
        if url.startswith(prefix):
            rest = url[len(prefix) :]
            return urljoin(base_url + "/", path.lstrip("/") + rest)
    return None


def modrinth_cdn_mirror(url: str, cdn_alt: str) -> str | None:
    if url.startswith("https://cdn.modrinth.com/"):
        return cdn_alt + url[len("https://cdn.modrinth.com") :]
    return None


def curseforge_cdn_mirror(url: str, cdn_alt: str) -> str | None:
    for host in ("https://edge.forgecdn.net", "https://mediafilez.forgecdn.net"):
        if url.startswith(host + "/"):
            return cdn_alt + url[len(host) :]
    return None


def download_url_candidates(url: str, mirror: MirrorConfig) -> Iterator[str]:
    yield url
    if mirror.enabled:
        m = bmcl_mirror_url(url, mirror.base_url)
        if m:
            yield m
    if mirror.enable_cdn_fallback and mirror.cdn_alt:
        m = modrinth_cdn_mirror(url, mirror.cdn_alt) or curseforge_cdn_mirror(
            url, mirror.cdn_alt
        )
        if m:
            yield m


def bmcl_mc_server_url(mc_version: str, base_url: str) -> str:
    return f"{base_url}/version/{mc_version}/server"


def bmcl_fabric_installer_url(base_url: str) -> str:
    return f"{base_url}/maven/net/fabricmc/fabric-installer/1.0.1/fabric-installer-1.0.1.jar"