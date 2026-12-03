from __future__ import annotations

# SPDX identifiers and common Modrinth license.id values
REDISTRIBUTABLE = frozenset(
    {
        "MIT",
        "Apache-2.0",
        "LGPL-3.0-only",
        "LGPL-3.0-or-later",
        "LGPL-2.1-only",
        "LGPL-2.1-or-later",
        "GPL-3.0-only",
        "GPL-3.0-or-later",
        "GPL-2.0-only",
        "GPL-2.0-or-later",
        "CC0-1.0",
        "BSD-2-Clause",
        "BSD-3-Clause",
        "ISC",
        "MPL-2.0",
        "Unlicense",
        "zlib",
        "0BSD",
        "BSL-1.0",
    }
)

REFERENCE_ONLY = frozenset(
    {
        "LicenseRef-All-Rights-Reserved",
        "ARR",
    }
)


class LicenseDecision:
    def __init__(self, allowed: bool, reference_only: bool, reason: str) -> None:
        self.allowed = allowed
        self.reference_only = reference_only
        self.reason = reason


def evaluate_license(
    license_id: str | None,
    license_name: str | None,
    *,
    extra_allow: list[str] | None = None,
    allow_unknown: bool = False,
    extra_reference: list[str] | None = None,
    slug: str | None = None,
    license_allow_slugs: dict[str, list[str]] | None = None,
) -> LicenseDecision:
    allow = set(REDISTRIBUTABLE)
    if extra_allow:
        allow.update(extra_allow)
    if slug and license_allow_slugs:
        slug_l = slug.lower()
        for key, lids in license_allow_slugs.items():
            if key.lower() == slug_l:
                allow.update(lids)
    ref_only = set(REFERENCE_ONLY)
    if extra_reference:
        ref_only.update(extra_reference)

    lid = (license_id or "").strip()
    lname = (license_name or "").strip()

    if lid in ref_only or lname.lower() in {"all rights reserved", "arr"}:
        return LicenseDecision(False, True, f"license restricted redistribution ({lid or lname})")

    if lid in allow:
        return LicenseDecision(True, False, "license allows redistribution")

    # Heuristic on license name
    lname_l = lname.lower()
    if any(x in lname_l for x in ("mit", "apache", "lgpl", "gpl", "bsd", "mozilla", "cc0", "unlicense")):
        return LicenseDecision(True, False, "license name suggests redistribution allowed")

    if not lid and not lname:
        if allow_unknown:
            return LicenseDecision(True, False, "unknown license (explicitly allowed by config)")
        return LicenseDecision(False, False, "missing license metadata")

    if allow_unknown:
        return LicenseDecision(True, False, f"unknown license {lid} allowed by config")

    return LicenseDecision(False, False, f"license not in allowlist: {lid or lname}")