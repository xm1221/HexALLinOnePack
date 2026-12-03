from __future__ import annotations

import json
import logging
import re
import subprocess
import time
from pathlib import Path

import httpx

from hexallinonepack.http_client import HttpClient
from hexallinonepack.mirror import MirrorConfig, bmcl_fabric_installer_url, bmcl_mc_server_url

log = logging.getLogger(__name__)

INSTALLER_URL = (
    "https://maven.fabricmc.net/net/fabricmc/fabric-installer/1.0.1/fabric-installer-1.0.1.jar"
)


def install_fabric_server(
    work_dir: Path,
    mc_version: str,
    loader_version: str,
    http: HttpClient,
) -> Path:
    work_dir.mkdir(parents=True, exist_ok=True)
    mirror = http.mirror
    installer = work_dir / "fabric-installer.jar"
    if not installer.is_file():
        installer_urls = [INSTALLER_URL]
        if mirror.enabled:
            installer_urls.append(bmcl_fabric_installer_url(mirror.base_url))
        last: Exception | None = None
        for url in installer_urls:
            try:
                installer.write_bytes(http.download_bytes(url))
                break
            except Exception as e:
                last = e
        else:
            raise RuntimeError(f"could not download fabric-installer: {last}") from last

    jar_path = work_dir / "fabric-server-launch.jar"
    cmd = [
        "java",
        "-jar",
        str(installer),
        "server",
        "-mcversion",
        mc_version,
        "-loader",
        loader_version,
        "-downloadMinecraft",
        "-dir",
        str(work_dir),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(
            f"fabric-installer failed:\n{proc.stdout}\n{proc.stderr}"
        )
    if not jar_path.is_file():
        raise RuntimeError("fabric-server-launch.jar was not created")
    return jar_path


def download_mods_from_mrpack(mrpack: Path, mods_dir: Path, http: HttpClient) -> int:
    import zipfile

    mods_dir.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(mrpack) as zf:
        index = json.loads(zf.read("modrinth.index.json"))
        count = 0
        for entry in index.get("files") or []:
            path = entry.get("path") or ""
            if not path.endswith(".jar"):
                continue
            name = Path(path).name
            dest = mods_dir / name
            if dest.is_file():
                count += 1
                continue
            urls = entry.get("downloads") or []
            if not urls:
                continue
            dest.write_bytes(http.download_bytes(urls[0]))
            count += 1
        return count


def run_server_smoke_test(
    server_dir: Path,
    *,
    java: str = "java",
    timeout_sec: int = 180,
    accept_eula: bool = True,
) -> tuple[bool, list[str], str]:
    eula = server_dir / "eula.txt"
    if accept_eula:
        eula.write_text("eula=true\n", encoding="utf-8")
    props = server_dir / "server.properties"
    if not props.is_file():
        props.write_text("online-mode=false\n", encoding="utf-8")

    log_file = server_dir / "logs" / "latest.log"
    if log_file.is_file():
        log_file.unlink()

    proc = subprocess.Popen(
        [java, "-Xmx2G", "-jar", "fabric-server-launch.jar", "nogui"],
        cwd=server_dir,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )

    output_chunks: list[str] = []
    issues: list[str] = []
    success = False

    patterns = [
        (re.compile(r"Mod .* requires .*", re.I), "missing_dependency"),
        (re.compile(r"does not have required dependency", re.I), "missing_dependency"),
        (re.compile(r"Incompatible mod set!", re.I), "incompatible"),
        (re.compile(r"is client side only", re.I), "client_only"),
        (re.compile(r"FAILED", re.I), "failed"),
        (re.compile(r"Done \(\d+\.\d+s\)! For help, type \"help\"", re.I), "started"),
    ]

    start = time.time()
    try:
        while time.time() - start < timeout_sec:
            if proc.poll() is not None and proc.stdout is None:
                break
            line = proc.stdout.readline() if proc.stdout else ""
            if not line and proc.poll() is not None:
                break
            if line:
                output_chunks.append(line)
                for pat, kind in patterns:
                    if pat.search(line):
                        issues.append(f"{kind}:{line.strip()}")
                        if kind == "started":
                            success = True
            if success:
                time.sleep(5)
                break
    finally:
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=15)
            except subprocess.TimeoutExpired:
                proc.kill()

    if log_file.is_file():
        output_chunks.append("\n--- latest.log ---\n")
        output_chunks.append(log_file.read_text(encoding="utf-8", errors="replace"))

    combined = "".join(output_chunks)
    return success, issues, combined


def suggest_blacklist_from_log(log_text: str) -> dict[str, list[str]]:
    mod_ids: set[str] = set()
    slugs: set[str] = set()
    offenders = re.compile(r"Mod '[^']+' \(([^)]+)\)", re.I)
    for line in log_text.splitlines():
        if "Incompatible mods found" in line:
            continue
        if not any(k in line for k in ("requires version", "is client", "Incompatible", "only the wrong version")):
            continue
        for m in offenders.finditer(line):
            mod_ids.add(m.group(1).lower())
        if "client side only" in line.lower():
            m2 = re.search(r"\(([^)]+)\)", line)
            if m2:
                mod_ids.add(m2.group(1).lower())
    # Do not blacklist core libraries resolved incorrectly; keep addon culprits only
    for core in ("fabric-api", "fabric", "fabricloader", "minecraft", "java"):
        mod_ids.discard(core)
    mod_ids.discard("fabric-language-kotlin")
    mod_ids.discard("patchouli")
    return {"mod_ids": sorted(mod_ids), "slugs": sorted(slugs), "names": []}