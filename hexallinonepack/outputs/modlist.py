from __future__ import annotations

from pathlib import Path

from hexallinonepack.models import BuildResult, SkipRecord


def write_modlist(result: BuildResult, path: Path, *, skipped: list[SkipRecord]) -> None:
    lines = [
        "# Mod list",
        "",
        f"**Loader:** {result.loader.value}  ",
        "",
        "| Name | Version | Loader(s) | Source | License |",
        "| --- | --- | --- | --- | --- |",
    ]
    for rf in result.files:
        lic = rf.license_id or rf.license_name or "—"
        loaders = ", ".join(rf.loaders) if rf.loaders else result.loader.value
        lines.append(
            f"| {rf.project_title} | {rf.version_number} | {loaders} | {rf.source.value} | {lic} |"
        )

    if skipped:
        lines.extend(["", "## Skipped", ""])
        for s in skipped:
            detail = f" — {s.detail}" if s.detail else ""
            lines.append(f"- **{s.slug_or_name}**: {s.reason}{detail}")

    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")