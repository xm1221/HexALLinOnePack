from __future__ import annotations

import logging
from collections import deque
from typing import Any

from hexallinonepack.fabric_mod_json import required_mod_ids_from_jar
from hexallinonepack.hexaddons_loader import AddonEntry, addon_seed_slugs
from hexallinonepack.http_client import HttpClient
from hexallinonepack.license_check import evaluate_license
from hexallinonepack.models import BuildResult, Loader, ResolvedFile, SkipRecord, Source
from hexallinonepack.sources.curseforge import CurseForgeClient
from hexallinonepack.sources.github_releases import GitHubReleasesClient
from hexallinonepack.sources.modrinth import ModrinthClient

log = logging.getLogger(__name__)


class DependencyResolver:
    def __init__(
        self,
        *,
        mr: ModrinthClient,
        cf: CurseForgeClient,
        gh: GitHubReleasesClient,
        loader: Loader,
        mc_version: str,
        source_priority: list[str],
        blacklist: dict[str, set[str]],
        blocked_versions: dict[str, list[str]],
        license_allow: list[str],
        license_allow_unknown: bool,
        license_reference_only: list[str],
        license_allow_slugs: dict[str, list[str]] | None = None,
        version_promote_slugs: list[str] | None = None,
        mod_id_aliases: dict[str, str] | None = None,
        jar_scan_dependencies: bool = False,
        http: HttpClient | None = None,
        fabric_loader_version: str = "0.20.1",
        for_server: bool = False,
    ) -> None:
        self.mr = mr
        self.cf = cf
        self.gh = gh
        self.loader = loader
        self.mc_version = mc_version
        self.source_priority = source_priority
        self.blacklist = blacklist
        self.blocked_versions = {k.lower(): set(v) for k, v in (blocked_versions or {}).items()}
        self.license_allow = license_allow
        self.license_allow_unknown = license_allow_unknown
        self.license_reference_only = license_reference_only
        self.license_allow_slugs = license_allow_slugs or {}
        self.version_promote_slugs = {s.lower() for s in (version_promote_slugs or [])}
        self.mod_id_aliases = {k.lower(): v for k, v in (mod_id_aliases or {}).items()}
        self.jar_scan_dependencies = jar_scan_dependencies
        self.http = http
        self.fabric_loader_version = fabric_loader_version
        self.for_server = for_server

        self.resolved_by_slug: dict[str, ResolvedFile] = {}
        self.resolved_by_project: dict[str, ResolvedFile] = {}
        self.skipped: list[SkipRecord] = []
        self._mr_project_cache: dict[str, dict[str, Any]] = {}
        # project_id -> set of required Modrinth version IDs (from dependency metadata)
        self._required_version_ids: dict[str, set[str]] = {}

    def is_blocked(self, slug: str, mod_id: str | None = None, name: str | None = None) -> bool:
        s = slug.lower()
        if s in self.blacklist["slugs"]:
            return True
        if mod_id and mod_id.lower() in self.blacklist["mod_ids"]:
            return True
        if name and name.lower() in self.blacklist["names"]:
            return True
        return False

    def blocked_versions_for(self, slug: str) -> set[str]:
        return self.blocked_versions.get(slug.lower(), set())

    def _skip(self, slug: str, reason: str, detail: str = "") -> None:
        self.skipped.append(SkipRecord(slug, reason, detail))
        log.warning("SKIP %s: %s %s", slug, reason, detail)

    def resolve_from_mr(self, slug_or_id: str) -> ResolvedFile | None:
        slug_or_id = slug_or_id.strip()
        if self.is_blocked(slug_or_id):
            self._skip(slug_or_id, "blacklisted")
            return None
        try:
            project = self.mr.get_project(slug_or_id)
        except Exception as e:
            self._skip(slug_or_id, "modrinth project not found", str(e))
            return None
        slug = (project.get("slug") or slug_or_id).lower()
        self._mr_project_cache[project["id"]] = project
        self._mr_project_cache[slug] = project

        if self.is_blocked(slug):
            self._skip(slug, "blacklisted")
            return None

        version = self.mr.pick_best_version(
            project,
            loader=self.loader,
            game_version=self.mc_version,
            blocked_versions=self.blocked_versions_for(slug),
        )
        if not version:
            self._skip(slug, "no compatible version", f"{self.loader.value} {self.mc_version}")
            return None

        lic = evaluate_license(
            (project.get("license") or {}).get("id") if isinstance(project.get("license"), dict) else str(project.get("license") or ""),
            (project.get("license") or {}).get("name") if isinstance(project.get("license"), dict) else None,
            extra_allow=self.license_allow,
            allow_unknown=self.license_allow_unknown,
            extra_reference=self.license_reference_only,
            slug=slug,
            license_allow_slugs=self.license_allow_slugs,
        )
        if not lic.allowed:
            if lic.reference_only:
                self._skip(slug, "license reference-only", lic.reason)
            else:
                self._skip(slug, "license not redistributable", lic.reason)
            return None

        rf = self.mr.version_to_file(project, version)
        if not rf:
            self._skip(slug, "no downloadable file")
            return None

        if self.for_server and rf.env_server == "unsupported":
            self._skip(slug, "client-only (server unsupported)")
            return None

        return rf

    def resolve_from_cf(self, slug: str) -> ResolvedFile | None:
        if not self.cf.available:
            return None
        slug = slug.strip()
        if self.is_blocked(slug):
            self._skip(slug, "blacklisted")
            return None
        mod = self.cf.get_mod_by_slug(slug)
        if not mod:
            return None
        s = (mod.get("slug") or slug).lower()
        file_info = self.cf.pick_best_file(
            mod,
            loader=self.loader,
            game_version=self.mc_version,
            blocked_versions=self.blocked_versions_for(s),
        )
        if not file_info:
            self._skip(s, "no compatible curseforge file")
            return None
        # CF API mod objects may not include SPDX; allow with allow_unknown config
        lic = evaluate_license(
            None,
            None,
            extra_allow=self.license_allow,
            allow_unknown=self.license_allow_unknown or True,
            extra_reference=self.license_reference_only,
        )
        if not lic.allowed:
            self._skip(s, "license not redistributable", lic.reason)
            return None
        return self.cf.file_to_resolved(mod, file_info)

    def resolve_from_gh(self, repo: str) -> ResolvedFile | None:
        repo = repo.strip()
        slug = repo.split("/")[-1].lower()
        if self.is_blocked(slug):
            self._skip(slug, "blacklisted")
            return None
        meta = self.gh.get_latest_release_asset(repo, loader=self.loader, game_version=self.mc_version)
        if not meta:
            return None
        lic = evaluate_license(None, None, allow_unknown=self.license_allow_unknown or True)
        if not lic.allowed:
            self._skip(slug, "license not redistributable", lic.reason)
            return None
        return self.gh.asset_to_resolved(meta)

    def resolve_any(self, seeds: list[tuple[str, str]]) -> ResolvedFile | None:
        by_kind = {k: v for k, v in seeds}
        for kind in self.source_priority:
            ident = by_kind.get(kind)
            if not ident:
                continue
            if kind == "mr":
                rf = self.resolve_from_mr(ident)
            elif kind == "cf":
                rf = self.resolve_from_cf(ident)
            elif kind == "gh":
                rf = self.resolve_from_gh(ident)
            else:
                continue
            if rf:
                return rf
        return None

    def _register(self, rf: ResolvedFile, *, replace: bool = False) -> None:
        key = rf.slug.lower()
        existing = self.resolved_by_slug.get(key)
        if existing and not replace:
            return
        self.resolved_by_slug[key] = rf
        self.resolved_by_project[rf.project_id] = rf

    def resolve_mr_version_id(self, version_id: str) -> ResolvedFile | None:
        try:
            version = self.mr.get_version(version_id)
            project = self.mr.get_project(version["project_id"])
        except Exception as e:
            log.debug("version %s not found: %s", version_id, e)
            return None
        slug = (project.get("slug") or project["id"]).lower()
        if self.is_blocked(slug):
            return None
        if self.mc_version not in (version.get("game_versions") or []):
            return None
        if self.loader.value not in (version.get("loaders") or []):
            return None
        lic = evaluate_license(
            (project.get("license") or {}).get("id") if isinstance(project.get("license"), dict) else str(project.get("license") or ""),
            (project.get("license") or {}).get("name") if isinstance(project.get("license"), dict) else None,
            extra_allow=self.license_allow,
            allow_unknown=self.license_allow_unknown,
            extra_reference=self.license_reference_only,
            slug=slug,
            license_allow_slugs=self.license_allow_slugs,
        )
        if not lic.allowed:
            return None
        rf = self.mr.version_to_file(project, version)
        if rf and self.for_server and rf.env_server == "unsupported":
            return None
        return rf

    def _promote_libraries(self) -> None:
        for slug in self.version_promote_slugs:
            rf = self.resolve_from_mr(slug)
            if rf:
                self._register(rf, replace=True)

    def _mod_id_to_slug(self, mod_id: str) -> str:
        key = mod_id.lower()
        if key in self.mod_id_aliases:
            return self.mod_id_aliases[key]
        found = self.mr.search_project_slug_by_mod_id(mod_id)
        return found or mod_id

    def _expand_jar_dependencies(self, queue: deque[tuple[str, str]]) -> None:
        if not self.jar_scan_dependencies or not self.http:
            return
        for rf in list(self.resolved_by_slug.values()):
            if rf.slug.lower() in self.version_promote_slugs:
                continue
            if rf.source != Source.MR or not rf.download_url:
                continue
            try:
                jar = self.http.download_bytes(rf.download_url)
            except Exception as e:
                log.debug("jar scan skip %s: %s", rf.slug, e)
                continue
            for mod_id in required_mod_ids_from_jar(jar):
                slug = self._mod_id_to_slug(mod_id).lower()
                if slug in self.resolved_by_slug or self.is_blocked(slug, mod_id):
                    continue
                queue.append(("mr", slug))

    def _enqueue_deps(self, rf: ResolvedFile, queue: deque[tuple[str, str]]) -> None:
        if rf.source != Source.MR:
            return
        try:
            version = self.mr.get_version(rf.version_id)
            for dep in self.mr.get_dependencies(version):
                pid = dep.get("project_id")
                if not pid:
                    continue
                vid = dep.get("version_id")
                if vid:
                    self._required_version_ids.setdefault(pid, set()).add(vid)
                    queue.append(("mr_version", vid))
                try:
                    dep_project = self.mr.get_project(pid)
                except Exception:
                    continue
                dep_slug = (dep_project.get("slug") or pid).lower()
                if not vid and dep_slug not in self.resolved_by_slug:
                    queue.append(("mr", dep_slug))
        except Exception as e:
            log.debug("dependency expansion failed for %s: %s", rf.slug, e)

    def build(
        self,
        seed_entries: list[AddonEntry],
        extra_seeds: list[str],
    ) -> BuildResult:
        queue: deque[tuple[str, str]] = deque()

        for slug in extra_seeds:
            queue.append(("mr", slug))

        for entry in seed_entries:
            for kind, ident in addon_seed_slugs(entry):
                queue.append((kind, ident))

        seen: set[str] = set()
        while queue:
            kind, ident = queue.popleft()
            ident_l = ident.lower()
            if kind == "mr_version":
                if ident in seen:
                    continue
                seen.add(ident)
                rf = self.resolve_mr_version_id(ident)
                if rf:
                    self._register(rf, replace=True)
                    self._enqueue_deps(rf, queue)
                continue

            if ident_l in seen:
                continue
            seen.add(ident_l)

            seeds = [(kind, ident)]
            if kind == "mr":
                rf = self.resolve_any(seeds)
            else:
                rf = self.resolve_any([(kind, ident)] + [("mr", ident)])

            if not rf:
                if kind != "mr":
                    rf = self.resolve_any([("mr", ident), ("cf", ident), ("gh", ident)])
                if not rf:
                    continue

            self._register(rf)
            self._enqueue_deps(rf, queue)

        # Satisfy pinned version_id requirements — keep the newest among all pins per project
        for pid, version_ids in self._required_version_ids.items():
            try:
                proj = self.mr.get_project(pid)
                slug = (proj.get("slug") or pid).lower()
            except Exception:
                slug = ""
            if slug in self.version_promote_slugs:
                continue
            best: ResolvedFile | None = None
            best_date = ""
            for vid in version_ids:
                rf = self.resolve_mr_version_id(vid)
                if not rf:
                    continue
                try:
                    ver = self.mr.get_version(vid)
                    published = ver.get("date_published") or ""
                except Exception:
                    published = ""
                if best is None or published > best_date:
                    best = rf
                    best_date = published
            if best:
                self._register(best, replace=True)

        self._promote_libraries()

        jar_queue: deque[tuple[str, str]] = deque()
        self._expand_jar_dependencies(jar_queue)
        while jar_queue:
            kind, ident = jar_queue.popleft()
            if kind == "mr" and ident.lower() not in self.resolved_by_slug:
                rf = self.resolve_from_mr(ident)
                if rf:
                    self._register(rf, replace=True)
                    self._enqueue_deps(rf, jar_queue)

        files = list(self.resolved_by_slug.values())
        files.sort(key=lambda f: f.project_title.lower())

        deps: dict[str, str] = {}
        if self.loader == Loader.FABRIC:
            deps["minecraft"] = self.mc_version
            deps["fabric-loader"] = self.fabric_loader_version
        else:
            deps["minecraft"] = self.mc_version
            deps["forge"] = "47.4.0"

        return BuildResult(loader=self.loader, files=files, skipped=self.skipped, dependencies=deps)