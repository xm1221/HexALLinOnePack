from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any


class Loader(str, Enum):
    FABRIC = "fabric"
    FORGE = "forge"


class Source(str, Enum):
    MR = "mr"
    CF = "cf"
    GH = "gh"


@dataclass
class AddonEntry:
    name: str
    addon_type: str
    modrinth_slug: str | None = None
    curseforge_slug: str | None = None
    github_repo: str | None = None
    platforms: list[str] | None = None
    game_versions: list[str] | None = None
    minor: bool = False
    raw: dict[str, Any] = field(default_factory=dict)


@dataclass
class ResolvedFile:
    project_id: str
    project_title: str
    slug: str
    version_id: str
    version_number: str
    filename: str
    download_url: str
    sha1: str | None
    sha512: str | None
    file_size: int
    source: Source
    license_id: str | None
    license_name: str | None
    loaders: list[str]
    game_versions: list[str]
    env_client: str | None
    env_server: str | None
    mod_id: str | None = None


@dataclass
class SkipRecord:
    slug_or_name: str
    reason: str
    detail: str = ""


@dataclass
class BuildResult:
    loader: Loader
    files: list[ResolvedFile]
    skipped: list[SkipRecord]
    dependencies: dict[str, str]