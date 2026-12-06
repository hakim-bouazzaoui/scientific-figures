"""Curated CRAN/Bioconductor R visualization package catalog & read-only install plans.

Zero subprocess execution: :func:`generate_install_plan` returns read-only R code
text for the user to inspect and run explicitly (CR-03 clean-room invariant).
"""

from __future__ import annotations

from collections.abc import Sequence
from copy import deepcopy
from typing import Any

from ..resource_loader import resource_json


def load_r_registry() -> dict[str, Any]:
    """Load the packaged ``r_packages_registry.json`` catalog."""

    return deepcopy(resource_json("r_packages_registry.json"))


def list_tiers() -> list[dict[str, Any]]:
    """Return ordered R package tiers with descriptions and package counts."""

    reg = load_r_registry()
    tiers_meta = reg.get("tiers") or {}
    packages = reg.get("packages") or []
    counts: dict[str, int] = {tier_id: 0 for tier_id in tiers_meta}
    for pkg in packages:
        tier_id = str(pkg.get("tier", ""))
        if tier_id in counts:
            counts[tier_id] += 1

    result: list[dict[str, Any]] = []
    for tier_id, meta in tiers_meta.items():
        result.append(
            {
                "tier": tier_id,
                "label": str(meta.get("label", tier_id)),
                "description": str(meta.get("description", "")),
                "domains": list(meta.get("domains") or []),
                "package_count": counts.get(tier_id, 0),
            }
        )
    return result


def list_packages(
    tier: str | None = None,
    domain: str | None = None,
    figure_type: str | None = None,
    repo: str | None = None,
    license_contains: str | None = None,
) -> list[dict[str, Any]]:
    """Filter curated R visualization packages by tier, domain, figure_type, repo, or license."""

    reg = load_r_registry()
    packages = reg.get("packages") or []

    tier_q = tier.strip().lower() if isinstance(tier, str) and tier.strip() else None
    domain_q = domain.strip().lower() if isinstance(domain, str) and domain.strip() else None
    fig_q = figure_type.strip().lower() if isinstance(figure_type, str) and figure_type.strip() else None
    repo_q = repo.strip().lower() if isinstance(repo, str) and repo.strip() else None
    lic_q = (
        license_contains.strip().lower()
        if isinstance(license_contains, str) and license_contains.strip()
        else None
    )

    matched: list[dict[str, Any]] = []
    for pkg in packages:
        if tier_q is not None and str(pkg.get("tier", "")).lower() != tier_q:
            continue
        if domain_q is not None:
            pkg_domains = [str(d).lower() for d in (pkg.get("domains") or [])]
            if domain_q not in pkg_domains:
                continue
        if fig_q is not None:
            pkg_figs = [str(ft).lower() for ft in (pkg.get("figure_types") or [])]
            if fig_q not in pkg_figs:
                continue
        if repo_q is not None and str(pkg.get("repo", "")).lower() != repo_q:
            continue
        if lic_q is not None and lic_q not in str(pkg.get("license", "")).lower():
            continue
        matched.append(deepcopy(pkg))
    return matched


def get_package(name: str) -> dict[str, Any]:
    """Look up an R package in the catalog (exact match first, then case-insensitive)."""

    query = str(name).strip()
    reg = load_r_registry()
    packages = reg.get("packages") or []
    for pkg in packages:
        if str(pkg.get("name", "")) == query:
            return deepcopy(pkg)
    query_lower = query.lower()
    for pkg in packages:
        if str(pkg.get("name", "")).lower() == query_lower:
            return deepcopy(pkg)
    raise KeyError(f"Unknown R package in scifig catalog: {name!r}")


def _format_r_char_vector(items: Sequence[str], indent: str = "  ") -> str:
    quoted = ",\n".join(f'{indent}"{item}"' for item in items)
    return f"c(\n{quoted}\n)"


def generate_install_plan(
    tiers: Sequence[str] | None = None,
    domains: Sequence[str] | None = None,
    use_renv: bool = False,
    *,
    include_core: bool = True,
    packages: Sequence[str] | None = None,
) -> str:
    """Generate a read-only R installation script for CRAN/Bioconductor packages.

    NEVER executes R or modifies the environment automatically.
    """

    reg = load_r_registry()
    valid_tiers = set((reg.get("tiers") or {}).keys())

    req_tiers = [str(t).strip() for t in (tiers or []) if str(t).strip()]
    req_domains = [str(d).strip().lower() for d in (domains or []) if str(d).strip()]
    req_pkgs = [str(p).strip() for p in (packages or []) if str(p).strip()]

    unknown_tiers = [t for t in req_tiers if t not in valid_tiers]
    if unknown_tiers:
        raise ValueError(
            f"Unknown R package tier(s): {', '.join(unknown_tiers)}. "
            f"Available tiers: {', '.join(sorted(valid_tiers))}"
        )

    if not req_tiers and not req_domains and not req_pkgs:
        req_tiers = ["core"]

    selected: dict[str, dict[str, Any]] = {}

    def _add_pkg(entry: dict[str, Any]) -> None:
        selected.setdefault(str(entry["name"]), entry)

    if include_core:
        for entry in list_packages(tier="core"):
            _add_pkg(entry)

    for tier_name in req_tiers:
        for entry in list_packages(tier=tier_name):
            _add_pkg(entry)

    for dom_name in req_domains:
        for entry in list_packages(domain=dom_name):
            _add_pkg(entry)

    for pkg_name in req_pkgs:
        try:
            _add_pkg(get_package(pkg_name))
        except KeyError:
            selected.setdefault(pkg_name, {"name": pkg_name, "repo": "CRAN", "tier": "custom"})

    cran_pkgs = [name for name, entry in selected.items() if str(entry.get("repo", "CRAN")) != "Bioconductor"]
    bioc_pkgs = [name for name, entry in selected.items() if str(entry.get("repo", "")) == "Bioconductor"]

    lines: list[str] = [
        "# scifig R package installation plan (READ-ONLY — inspect and execute explicitly)",
        "# Policy: install_dependencies_silently = FALSE",
        "# Clean-room boundary: external Rscript subprocess only; scifig never installs packages silently.",
        f"# Selected tiers: {', '.join(req_tiers) if req_tiers else '(none)'}",
        f"# Selected domains: {', '.join(req_domains) if req_domains else '(none)'}",
        f"# Packages: {len(cran_pkgs)} CRAN, {len(bioc_pkgs)} Bioconductor",
        "",
    ]

    if use_renv:
        renv_specs = list(cran_pkgs) + [f"bioc::{name}" for name in bioc_pkgs]
        lines.extend(
            [
                'if (!requireNamespace("renv", quietly = TRUE)) {',
                '  stop("Install renv explicitly (install.packages(\'renv\')) before running this plan.")',
                "}",
                f"renv_packages <- {_format_r_char_vector(renv_specs)}",
                "renv::install(renv_packages)",
                "",
            ]
        )
        return "\n".join(lines)

    if cran_pkgs:
        lines.extend(
            [
                f"cran_pkgs <- {_format_r_char_vector(cran_pkgs)}",
                "missing_cran <- setdiff(cran_pkgs, rownames(installed.packages()))",
                "if (length(missing_cran) > 0L) {",
                '  install.packages(missing_cran, repos = "https://cloud.r-project.org")',
                "}",
                "",
            ]
        )

    if bioc_pkgs:
        lines.extend(
            [
                f"bioc_pkgs <- {_format_r_char_vector(bioc_pkgs)}",
                "missing_bioc <- setdiff(bioc_pkgs, rownames(installed.packages()))",
                "if (length(missing_bioc) > 0L) {",
                '  if (!requireNamespace("BiocManager", quietly = TRUE)) {',
                '    install.packages("BiocManager", repos = "https://cloud.r-project.org")',
                "  }",
                "  BiocManager::install(missing_bioc, update = FALSE, ask = FALSE)",
                "}",
                "",
            ]
        )

    return "\n".join(lines)
