# HexALLinOnePack

Automated modpack builder that aggregates **Hex Casting** addons listed in [hexaddons](https://github.com/SamsTheNerd/hexaddons), resolves dependencies from Modrinth, CurseForge, and GitHub Releases, and emits Modrinth-compatible `.mrpack` files plus human-readable mod lists.

## Requirements

- Python **3.10+**
- Optional: `java` (for `server-test` only)
- Optional tokens:
  - `CURSEFORGE_API_KEY`
  - `GITHUB_TOKEN` / `GH_TOKEN`

## Install

```bash
pip install -e .
```

## Configuration

Defaults live in [`config.default.yaml`](config.default.yaml). Override with `config.yaml` in the repo root.

- **`blacklist`**: block mods by Mod ID, platform slug, or hexaddons display name
- **`blocked_versions`**: deny specific version strings per slug
- **`server_blacklist`**: defaults for dedicated-server incompatibilities
- **`source_priority`**: default `mr → cf → gh`
- **`hexaddons.include_interop`**: include interoperability entries from hexaddons

## CLI

```bash
hexpack build --loader fabric
hexpack build --loader fabric --bundle-jars --curseforge-zip
hexpack build --loader fabric --server-safe
hexpack build --loader forge
hexpack server-test dist/hex-casting-all-in-one-fabric-1.0.0.mrpack --clean
```

Outputs under `dist/`:

- `.mrpack` with `modrinth.index.json`
- `MODLIST_<LOADER>.md`
- optional CurseForge-style `.zip` manifest

## BMCL mirrors

[BMCLAPI](https://bmclapidoc.bangbang93.com/) (`mirrors.bmcl`) rewrites Minecraft/Fabric/Forge/Maven download URLs when official hosts fail (see project `hexallinonepack/mirror.py`).

BMCL does not mirror Modrinth/CurseForge APIs. Optional `mirrors.mod_platform` provides compatible API/CDN fallbacks when official mod endpoints are unreachable.

Server smoke tests accept the Minecraft EULA when `server_test.accept_eula` is true (default).

## Resolution

1. Fetch `hexaddons.json` and filter by loader / MC version / type.
2. Resolve each addon using configured source priority.
3. Recursively expand **required** Modrinth dependencies (deduplicated); `version_promote_slugs` bumps core libraries; optional JAR `fabric.mod.json` scan.
4. Enforce license allowlists; skipped mods are listed under **Skipped** in `MODLIST`.

Requests use exponential backoff and a disk cache under `.cache/hexallinonepack/`.

## CI & Releases

[`ci.yml`](.github/workflows/ci.yml) runs on push/PR (~1 min, no full modpack resolve). Full [`build-release.yml`](.github/workflows/build-release.yml) runs only on `v*` tags or manual dispatch — full resolves are too expensive for every PR.

## Server smoke test

Run `hexpack server-test` against a generated `.mrpack`. Logs land in `sandbox/fabric-server/`; merge `suggested-blacklist.json` into your `config.yaml` as needed.

中文说明见 [README.md](README.md).