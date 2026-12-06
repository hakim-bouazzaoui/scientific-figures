"""CLI subcommands for ``scifig r`` (doctor, catalog, install-plan, init-theme, env-snapshot)."""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from .bridge import capture_r_environment, materialize_r_theme
from .packages import generate_install_plan, list_packages, list_tiers
from .runtime import detect_r_runtime


def register_r_subparser(subparsers: argparse._SubParsersAction) -> argparse.ArgumentParser:
    """Register the ``r`` command group on a parent ``argparse`` subparsers action."""

    r_parser = subparsers.add_parser(
        "r",
        help="Inspect R runtime, browse curated CRAN/Bioconductor catalog, and emit read-only install plans",
    )
    r_sub = r_parser.add_subparsers(dest="r_command", required=True)

    # 1. scifig r doctor
    p_doc = r_sub.add_parser(
        "doctor",
        help="Check Rscript availability, renv, Cairo/SVG capabilities, Arial/Liberation Sans fonts, and required packages",
    )
    p_doc.add_argument("--tiers", nargs="+", default=None, help="Package tier(s) to check (default: core)")
    p_doc.add_argument(
        "--domain",
        "--domains",
        dest="domains",
        nargs="+",
        default=None,
        help="Scientific domain(s) to check",
    )
    p_doc.add_argument("--packages", nargs="+", default=None, help="Explicit R package names to check")
    p_doc.add_argument("--project-root", default=".", help="Project root directory for renv discovery")
    p_doc.add_argument("--rscript", default=None, help="Explicit path to Rscript executable")
    p_doc.add_argument("--no-renv", action="store_true", help="Ignore project renv and probe vanilla R")
    p_doc.add_argument("--human", action="store_true", help="Print a human-readable diagnostic report")
    p_doc.add_argument(
        "--strict",
        action="store_true",
        help="Exit 2 when any checked R package or Cairo capability is missing",
    )

    # 2. scifig r catalog
    p_cat = r_sub.add_parser("catalog", help="List curated CRAN/Bioconductor R visualization packages")
    p_cat.add_argument("--tier", default=None, help="Filter by tier ID")
    p_cat.add_argument("--domain", default=None, help="Filter by scientific domain")
    p_cat.add_argument("--figure-type", dest="figure_type", default=None, help="Filter by figure_type")
    p_cat.add_argument("--repo", default=None, help="Filter by repository (CRAN or Bioconductor)")
    p_cat.add_argument(
        "--license-contains",
        dest="license_contains",
        default=None,
        help="Filter by substring in license identifier",
    )
    p_cat.add_argument("--human", action="store_true", help="Print a formatted human-readable table")

    # 3. scifig r install-plan
    p_plan = r_sub.add_parser(
        "install-plan",
        help="Generate a read-only R installation script (never executed automatically)",
    )
    p_plan.add_argument("--tiers", nargs="+", default=None, help="Package tier(s) to include")
    p_plan.add_argument(
        "--domains",
        "--domain",
        dest="domains",
        nargs="+",
        default=None,
        help="Domain(s) to include",
    )
    p_plan.add_argument("--packages", nargs="+", default=None, help="Explicit package name(s) to include")
    p_plan.add_argument("--no-core", action="store_true", help="Do not auto-include core tier packages")
    p_plan.add_argument("--renv", action="store_true", help="Emit renv::install() script with bioc:: prefixes")
    p_plan.add_argument("--out", default=None, help="Write read-only R script to this path instead of stdout")

    # 4. scifig r init-theme
    p_theme = r_sub.add_parser(
        "init-theme",
        help="Copy packaged scifig_theme.R to a target file for standalone R scripts",
    )
    p_theme.add_argument("--out", required=True, help="Destination path for scifig_theme.R")

    # 5. scifig r env-snapshot
    p_snap = r_sub.add_parser(
        "env-snapshot",
        help="Emit a SHA-256-hashed R environment snapshot for manifest provenance",
    )
    p_snap.add_argument("--packages", nargs="+", default=None, help="Subset of R packages to record")
    p_snap.add_argument("--project-root", default=".", help="Project root directory for renv discovery")
    p_snap.add_argument("--rscript", default=None, help="Explicit path to Rscript executable")
    p_snap.add_argument("--no-renv", action="store_true", help="Ignore project renv and probe vanilla R")
    p_snap.add_argument("--out", default=None, help="Optional JSON output file path")

    return r_parser


def _collect_checked_packages(
    tiers: Sequence[str] | None,
    domains: Sequence[str] | None,
    packages: Sequence[str] | None,
) -> list[str]:
    selected: list[str] = []
    seen: set[str] = set()

    def _add(name: str) -> None:
        if name not in seen:
            seen.add(name)
            selected.append(name)

    req_tiers = list(tiers or [])
    req_domains = list(domains or [])
    req_pkgs = list(packages or [])
    if not req_tiers and not req_domains and not req_pkgs:
        req_tiers = ["core"]

    for tier_name in req_tiers:
        for entry in list_packages(tier=tier_name):
            _add(str(entry["name"]))
    for dom_name in req_domains:
        for entry in list_packages(domain=dom_name):
            _add(str(entry["name"]))
    for pkg_name in req_pkgs:
        _add(str(pkg_name))
    return selected


def _cmd_doctor(args: argparse.Namespace) -> int:
    info = detect_r_runtime(
        project_root=args.project_root,
        rscript=args.rscript,
        use_renv=not bool(args.no_renv),
    )
    expected = _collect_checked_packages(args.tiers, args.domains, args.packages)
    installed = [p for p in expected if info.has_package(p)]
    missing = [p for p in expected if not info.has_package(p)]
    font_ok = any(
        isinstance(f, dict) and bool(f.get("metric_compatible_arial"))
        for f in info.fonts.values()
    )
    cairo_ok = bool(info.capabilities.get("cairo", False))

    strict = bool(args.strict)
    if not info.available:
        ok = False
        exit_code = 2
    elif strict and (missing or not cairo_ok):
        ok = False
        exit_code = 2
    else:
        ok = True
        exit_code = 0

    payload: dict[str, Any] = {
        "ok": ok,
        "strict": strict,
        "runtime": info.to_dict(),
        "checked_packages": expected,
        "installed": installed,
        "missing": missing,
        "cairo_available": cairo_ok,
        "font_metric_compatible_arial": font_ok,
    }

    if args.human:
        lines = [
            "R Doctor",
            f"  Status:     {'OK' if ok else 'FAIL'}",
            f"  Rscript:    {info.rscript_path or '(not found)'}",
            f"  Version:    {info.r_version or '(unavailable)'}",
            f"  renv:       detected={info.renv_detected}, active={info.renv_active}",
            f"  Cairo:      {cairo_ok}",
            f"  Arial font: metric_compatible={font_ok}",
            f"  Packages:   {len(installed)}/{len(expected)} installed",
        ]
        if missing:
            lines.append(f"  Missing:    {', '.join(missing)}")
            lines.append("  Next step:  run `scifig r install-plan` to inspect a read-only install script.")
        if info.error:
            lines.append(f"  Error:      {info.error}")
        print("\n".join(lines))
    else:
        print(json.dumps(payload, indent=2, ensure_ascii=False))
    return exit_code


def _cmd_catalog(args: argparse.Namespace) -> int:
    pkgs = list_packages(
        tier=args.tier,
        domain=args.domain,
        figure_type=args.figure_type,
        repo=args.repo,
        license_contains=args.license_contains,
    )
    if args.human:
        lines = [f"scifig R Catalog ({len(pkgs)} packages)"]
        for pkg in pkgs:
            lines.append(
                f"  - {pkg['name']:<22} [{pkg['tier']:<22}] {pkg['repo']:<12} ({pkg['license']}) — {pkg['role']}"
            )
        print("\n".join(lines))
    else:
        print(
            json.dumps(
                {
                    "count": len(pkgs),
                    "tiers": list_tiers(),
                    "packages": pkgs,
                },
                indent=2,
                ensure_ascii=False,
            )
        )
    return 0


def _cmd_install_plan(args: argparse.Namespace) -> int:
    try:
        script_text = generate_install_plan(
            tiers=args.tiers,
            domains=args.domains,
            use_renv=bool(args.renv),
            include_core=not bool(args.no_core),
            packages=args.packages,
        )
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 2

    if args.out:
        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(script_text, encoding="utf-8")
        print(
            json.dumps(
                {
                    "ok": True,
                    "path": str(out_path),
                    "use_renv": bool(args.renv),
                    "executed": False,
                },
                indent=2,
                ensure_ascii=False,
            )
        )
    else:
        print(script_text, end="")
    return 0


def _cmd_init_theme(args: argparse.Namespace) -> int:
    out_path = materialize_r_theme(args.out)
    print(json.dumps({"ok": True, "path": str(out_path)}, indent=2, ensure_ascii=False))
    return 0


def _cmd_env_snapshot(args: argparse.Namespace) -> int:
    snap = capture_r_environment(
        packages=args.packages,
        project_root=args.project_root,
        rscript=args.rscript,
        use_renv=not bool(args.no_renv),
    )
    rendered = json.dumps(snap, indent=2, ensure_ascii=False)
    if args.out:
        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(rendered + "\n", encoding="utf-8")
    print(rendered)
    return 0


def dispatch_r(args: argparse.Namespace) -> int:
    """Dispatch parsed ``scifig r <subcommand>`` arguments."""

    subcmd = getattr(args, "r_command", None)
    if subcmd == "doctor":
        return _cmd_doctor(args)
    if subcmd == "catalog":
        return _cmd_catalog(args)
    if subcmd == "install-plan":
        return _cmd_install_plan(args)
    if subcmd == "init-theme":
        return _cmd_init_theme(args)
    if subcmd == "env-snapshot":
        return _cmd_env_snapshot(args)
    raise ValueError(f"Unknown r subcommand: {subcmd!r}")


def main(argv: Sequence[str] | None = None) -> int:
    """Standalone CLI entrypoint for ``scifig r ...`` subcommands."""

    parser = argparse.ArgumentParser(prog="scifig")
    subparsers = parser.add_subparsers(dest="command", required=True)
    register_r_subparser(subparsers)
    parsed = parser.parse_args(list(argv) if argv is not None else None)
    return dispatch_r(parsed)
