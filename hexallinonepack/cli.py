from __future__ import annotations

import argparse
import logging
import shutil
import sys
from pathlib import Path

from rich.console import Console
from rich.logging import RichHandler

from hexallinonepack.cache import FileCache
from hexallinonepack.config import DEFAULT_CONFIG_PATH, load_config, merged_blacklist
from hexallinonepack.hexaddons_loader import fetch_hexaddons, filter_addons
from hexallinonepack.http_client import HttpClient
from hexallinonepack.mirror import MirrorConfig
from hexallinonepack.models import Loader
from hexallinonepack.outputs.curseforge_manifest import build_curseforge_zip
from hexallinonepack.outputs.modlist import write_modlist
from hexallinonepack.outputs.mrpack import build_mrpack
from hexallinonepack.resolver import DependencyResolver
from hexallinonepack.server_test import (
    download_mods_from_mrpack,
    install_fabric_server,
    run_server_smoke_test,
    suggest_blacklist_from_log,
)
from hexallinonepack.sources.curseforge import CurseForgeClient
from hexallinonepack.sources.github_releases import GitHubReleasesClient
from hexallinonepack.sources.modrinth import ModrinthClient

console = Console()


def setup_logging(verbose: bool) -> None:
    level = logging.DEBUG if verbose else logging.INFO
    logging.basicConfig(
        level=level,
        format="%(message)s",
        datefmt="[%X]",
        handlers=[RichHandler(rich_tracebacks=True, console=console)],
    )


def cmd_build(args: argparse.Namespace) -> int:
    cfg = load_config(Path(args.config) if args.config else DEFAULT_CONFIG_PATH)
    loader = Loader(args.loader)
    mc = cfg.get("minecraft_version") or "1.20.1"
    cache_dir = Path(cfg.get("cache_dir") or ".cache/hexallinonepack")
    output_dir = Path(args.output or cfg.get("output_dir") or "dist")

    cache = FileCache(cache_dir)
    http = HttpClient(cache, mirror=MirrorConfig.from_config(cfg))
    try:
        hexaddons_url = (cfg.get("hexaddons") or {}).get("url")
        entries = fetch_hexaddons(http, hexaddons_url)
        ha = cfg.get("hexaddons") or {}
        filtered = filter_addons(
            entries,
            include_interop=bool(ha.get("include_interop")),
            include_minor_interop=bool(ha.get("include_minor_interop")),
            target_loader=loader.value,
            mc_version=mc,
        )

        pack = cfg.get("pack") or {}
        extra = (cfg.get("extra_seeds") or {}).get(loader.value) or []

        loader_ver = (
            pack.get("fabric_loader") if loader == Loader.FABRIC else pack.get("forge_version")
        ) or "0.0.0"
        resolver_cfg = cfg.get("resolver") or {}

        resolver = DependencyResolver(
            mr=ModrinthClient(http),
            cf=CurseForgeClient(http),
            gh=GitHubReleasesClient(http),
            loader=loader,
            mc_version=mc,
            source_priority=cfg.get("source_priority") or ["mr", "cf", "gh"],
            blacklist=merged_blacklist(cfg),
            blocked_versions=cfg.get("blocked_versions") or {},
            license_allow=cfg.get("license_allow") or [],
            license_allow_unknown=bool(cfg.get("license_allow_unknown")),
            license_reference_only=cfg.get("license_reference_only") or [],
            license_allow_slugs=cfg.get("license_allow_slugs") or {},
            version_promote_slugs=cfg.get("version_promote_slugs") or [],
            mod_id_aliases=cfg.get("mod_id_aliases") or {},
            jar_scan_dependencies=bool(resolver_cfg.get("jar_scan_dependencies")),
            http=http,
            fabric_loader_version=loader_ver,
            for_server=args.server_safe,
        )

        result = resolver.build(filtered, extra)
        result.dependencies["minecraft"] = mc
        if loader == Loader.FABRIC:
            result.dependencies["fabric-loader"] = loader_ver
        else:
            result.dependencies["forge"] = loader_ver

        suffix = loader.value
        pack_name = pack.get("name") or "Hex Casting All-in-One"
        pack_version = pack.get("version") or "1.0.0"
        summary = pack.get("summary") or ""

        mrpack_path = output_dir / f"hex-casting-all-in-one-{suffix}-{pack_version}.mrpack"
        index = build_mrpack(
            result,
            name=pack_name,
            version_id=f"{pack_version}+{suffix}",
            summary=summary,
            output_path=mrpack_path,
            loader_version=loader_ver,
            download_jars=args.bundle_jars,
            http_download=http.download_bytes if args.bundle_jars else None,
        )

        modlist_path = output_dir / f"MODLIST_{suffix.upper()}.md"
        write_modlist(result, modlist_path, skipped=resolver.skipped)

        if args.curseforge_zip:
            cf_zip = output_dir / f"hex-casting-all-in-one-{suffix}-{pack_version}.zip"
            build_curseforge_zip(
                result,
                name=pack_name,
                version=pack_version,
                output_path=cf_zip,
                minecraft_version=mc,
                loader_version=loader_ver,
            )

        import json

        meta_path = output_dir / f"build-meta-{suffix}.json"
        meta_path.write_text(
            json.dumps(
                {
                    "loader": loader.value,
                    "minecraft": mc,
                    "mods": len(result.files),
                    "skipped": len(resolver.skipped),
                    "mrpack": str(mrpack_path),
                    "index_dependencies": index.get("dependencies"),
                },
                indent=2,
            ),
            encoding="utf-8",
        )

        console.print(f"[green]Built[/green] {len(result.files)} mods -> {mrpack_path}")
        console.print(f"[green]Mod list[/green] -> {modlist_path}")
        if resolver.skipped:
            console.print(f"[yellow]Skipped {len(resolver.skipped)}[/yellow] entries (see MODLIST)")
        if not CurseForgeClient(http).available:
            console.print("[dim]CURSEFORGE_API_KEY not set; CF fallback disabled[/dim]")
    finally:
        http.close()

    return 0


def cmd_server_test(args: argparse.Namespace) -> int:
    cfg = load_config(Path(args.config) if args.config else DEFAULT_CONFIG_PATH)
    mc = cfg.get("minecraft_version") or "1.20.1"
    pack = cfg.get("pack") or {}
    loader_ver = pack.get("fabric_loader") or "0.16.14"
    cache_dir = Path(cfg.get("cache_dir") or ".cache/hexallinonepack")
    server_dir = Path(args.server_dir or "sandbox/fabric-server")
    mrpack = Path(args.mrpack)

    if server_dir.exists() and args.clean:
        shutil.rmtree(server_dir)
    server_dir.mkdir(parents=True, exist_ok=True)

    ok = False
    cache = FileCache(cache_dir)
    http = HttpClient(cache, mirror=MirrorConfig.from_config(cfg))
    try:
        console.print("Installing Fabric server launcher...")
        install_fabric_server(server_dir, mc, loader_ver, http)

        mods_dir = server_dir / "mods"
        count = download_mods_from_mrpack(mrpack, mods_dir, http)
        console.print(f"Downloaded {count} mod JARs into {mods_dir}")

        accept_eula = bool((cfg.get("server_test") or {}).get("accept_eula", True))
        ok, issues, log_text = run_server_smoke_test(
            server_dir,
            java=args.java,
            timeout_sec=args.timeout,
            accept_eula=accept_eula,
        )

        log_path = server_dir / "smoke-test-output.log"
        log_path.write_text(log_text, encoding="utf-8")

        suggestions = suggest_blacklist_from_log(log_text)
        suggest_path = server_dir / "suggested-blacklist.json"
        suggest_path.write_text(
            __import__("json").dumps(suggestions, indent=2),
            encoding="utf-8",
        )

        if ok:
            console.print("[green]Server reached ready state (smoke test passed).[/green]")
        else:
            console.print("[red]Server smoke test failed or timed out.[/red]")
            for issue in issues[:30]:
                console.print(f"  - {issue.strip()}")
        console.print(f"Full log: {log_path}")
        console.print(f"Suggested blacklist delta: {suggest_path}")
    finally:
        http.close()

    return 0 if ok else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="hexpack", description="Hex Casting all-in-one modpack builder")
    parser.add_argument("--config", help="Path to config YAML (default: config.default.yaml + config.yaml)")
    parser.add_argument("-v", "--verbose", action="store_true")
    sub = parser.add_subparsers(dest="command", required=True)

    p_build = sub.add_parser("build", help="Resolve dependencies and build modpack")
    p_build.add_argument("--loader", choices=["fabric", "forge"], default="fabric")
    p_build.add_argument("--output", help="Output directory")
    p_build.add_argument("--bundle-jars", action="store_true", help="Embed JARs in .mrpack overrides")
    p_build.add_argument("--curseforge-zip", action="store_true", help="Also emit CurseForge-style manifest zip")
    p_build.add_argument(
        "--server-safe",
        action="store_true",
        help="Exclude client-only mods (env.server=unsupported) during resolution",
    )
    p_build.set_defaults(func=cmd_build)

    p_srv = sub.add_parser("server-test", help="Smoke-test a .mrpack on a Fabric dedicated server")
    p_srv.add_argument("mrpack", help="Path to .mrpack file")
    p_srv.add_argument("--server-dir", default="sandbox/fabric-server")
    p_srv.add_argument("--java", default="java")
    p_srv.add_argument("--timeout", type=int, default=180)
    p_srv.add_argument("--clean", action="store_true")
    p_srv.set_defaults(func=cmd_server_test)

    args = parser.parse_args(argv)
    setup_logging(args.verbose)
    return int(args.func(args))


if __name__ == "__main__":
    sys.exit(main())