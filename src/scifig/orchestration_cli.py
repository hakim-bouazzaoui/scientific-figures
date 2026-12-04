"""CLI for paper/presentation-level orchestration."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from typing import Sequence

import yaml

from .derivatives import derive_medium, derive_powerpoint_bundle
from .figure_set import audit_figure_set, build_figure_set, load_figure_set, write_figure_set
from .journal import new_journal_profile, validate_journal_profile, write_journal_profile
from .fignimble_journals import load_presets, resolve_journal_preset
from .journal_derivatives import derive_journal_set
from .fignimble_resize import write_resized_source
from .manifest import export_eln_provenance_entries
from .pptx_native import compose_pptx
from .text_artifacts import build_text_artifacts, write_text_artifacts


def _print(payload) -> None:
    print(json.dumps(payload, indent=2, ensure_ascii=False))


def _dispatch_orchestration(args: argparse.Namespace) -> int:
    if args.command == "set":
        if args.set_command == "adapt":
            _print(derive_journal_set(args.manifest, args.journal, args.out_dir, root=args.root, profile_path=args.journal_profile))
            return 0
        if args.set_command == "eln-export":
            out_target = Path(args.out)
            if not out_target.is_absolute():
                out_target = Path(args.root) / out_target
            payload = export_eln_provenance_entries(
                args.manifest,
                root=args.root,
                out_path=out_target,
            )
            _print({"out": str(out_target), **payload})
            return 0
        if args.set_command == "init":
            outputs: dict[str, list[str]] = {}
            for token in args.output:
                if "=" not in token:
                    raise ValueError("--output must use figure_id=path")
                figure_id, raw_path = token.split("=", 1)
                outputs.setdefault(figure_id, []).append(raw_path)
            payload = build_figure_set(args.set_id, args.contracts, purpose=args.purpose, outputs=outputs)
            target = write_figure_set(payload, args.out)
            _print({"manifest": str(target), "figures": len(payload["figures"])})
            return 0
        payload = load_figure_set(args.manifest)
        report = audit_figure_set(payload, root=args.root, font_size_tolerance_pt=args.font_size_tolerance_pt)
        _print(report)
        return 2 if any(item.get("severity") == "error" for item in report["findings"]) else 0
    if args.command == "derive":
        if args.powerpoint:
            if args.purpose != "slides":
                raise ValueError("--powerpoint is only valid with --purpose slides")
            result = derive_powerpoint_bundle(args.contract, args.render_spec, args.out_dir, width_in=args.width_in or 10.5)
        else:
            result = derive_medium(args.contract, args.render_spec, args.out_dir, purpose=args.purpose, width_in=args.width_in, height_in=args.height_in)
        _print(result)
        return 0
    if args.command == "text":
        payload = build_text_artifacts(args.contract)
        if args.out:
            target = write_text_artifacts(payload, args.out)
            _print({"artifact": str(target), **payload})
        else:
            _print(payload)
        return 0
    if args.command == "pptx":
        target = compose_pptx(args.figures, args.out, titles=args.title)
        _print({"pptx": str(target)})
        return 0
    if args.command == "journal":
        if args.journal_command == "resize":
            _print(write_resized_source(args.figure, args.out, args.width_mm, args.max_height_mm))
            return 0
        if args.journal_command == "list":
            _print(load_presets())
            return 0
        if args.journal_command == "resolve":
            resolved = resolve_journal_preset(args.journal)
            if args.out:
                profile = new_journal_profile(resolved["preset"]["name"])
                profile["fignimble"] = resolved
                # Keep documented field-level guidance separate from provisional rendering defaults.
                profile["requirements"] = (resolved.get("documented_guidance") or {}).get("requirements", {})
                write_journal_profile(profile, args.out)
            _print(resolved)
            return 0
        if args.journal_command == "init":
            payload = new_journal_profile(args.journal)
            target = write_journal_profile(payload, args.out)
            _print({"profile": str(target), **payload})
            return 0
        payload = json.loads(Path(args.profile).read_text(encoding="utf-8"))
        if args.journal_command == "verify":
            requirements = json.loads(Path(args.requirements_json).read_text(encoding="utf-8"))
            if not isinstance(requirements, dict) or not requirements:
                raise ValueError("requirements JSON must be a non-empty object")
            payload["status"] = "verified"
            payload["sources"] = list(args.source)
            payload["accessed_at"] = args.accessed_at
            payload["requirements"] = requirements
            findings = validate_journal_profile(payload)
            if any(item["severity"] == "error" for item in findings):
                _print({"valid": False, "findings": findings})
                return 2
            write_journal_profile(payload, args.profile)
            _print({"valid": True, "profile": str(args.profile), "status": "verified", "findings": []})
            return 0
        findings = validate_journal_profile(payload)
        _print({"valid": not any(item["severity"] == "error" for item in findings), "findings": findings})
        return 2 if any(item["severity"] == "error" for item in findings) else 0
    raise RuntimeError("unreachable")


def register_orchestration_subparsers(sub: argparse._SubParsersAction) -> None:
    set_cmd = sub.add_parser(
        "set",
        help="figure-set manifest and consistency audit",
        description=(
            "Manage multi-figure sets across manuscripts and slide decks: initialize figure-set "
            "manifests from Figure Contracts, plan non-destructive journal derivatives, audit "
            "cross-figure palette/typography consistency, and export ELN SHA-256 provenance."
        ),
        epilog=(
            "Examples:\n"
            "  scifig set init paper-main .scifig/figures/fig1/contract.yaml .scifig/figures/fig2/contract.yaml --purpose manuscript\n"
            "  scifig set adapt .scifig/figure-set.json --journal \"npj Genomic Medicine\" --out-dir results/npj-adapt\n"
            "  scifig set audit .scifig/figure-set.json --root . --font-size-tolerance-pt 1.0\n"
            "  scifig set eln-export .scifig/figure-set.json --root . --out .scifig/eln-figure-provenance.json"
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    set_sub = set_cmd.add_subparsers(dest="set_command", required=True)

    set_init = set_sub.add_parser(
        "init",
        help="build a figure-set JSON manifest from Figure Contracts",
        description=(
            "Reads one or more Figure Contract files (YAML/JSON), validates unique figure_id "
            "entries, binds optional figure output paths, and writes a figure-set manifest JSON "
            "to --out. Use before running set-wide audits, journal adaptation, or ELN export."
        ),
        epilog=(
            "Examples:\n"
            "  scifig set init paper-main .scifig/figures/fig1/contract.yaml .scifig/figures/fig2/contract.yaml --purpose manuscript\n"
            "  scifig set init oncology-figset fig1/contract.yaml fig2/contract.yaml --output fig1=results/km.pdf --output fig2=results/forest.pdf --out .scifig/figure-set.json"
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    set_init.add_argument("set_id", help="identifier for the figure set (e.g., paper-main)")
    set_init.add_argument("contracts", nargs="+", help="one or more Figure Contract paths (YAML or JSON)")
    set_init.add_argument("--purpose", help="optional shared target purpose (e.g., manuscript, slides, poster)")
    set_init.add_argument("--output", action="append", default=[], help="figure_id=path; repeat for multiple outputs")
    set_init.add_argument("--out", default=".scifig/figure-set.json", help="output figure-set manifest JSON path (default: .scifig/figure-set.json)")
    set_init.set_defaults(func=_dispatch_orchestration)

    set_adapt = set_sub.add_parser(
        "adapt",
        help="plan non-destructive journal derivatives of native Fignimble figures",
        description=(
            "Reads a figure-set manifest JSON and optional verified journal profile JSON, creates "
            "non-destructive journal-targeted contract and render-spec copies under an empty "
            "--out-dir without modifying original sources, and prints a JSON planning summary."
        ),
        epilog=(
            "Examples:\n"
            "  scifig set adapt .scifig/figure-set.json --journal \"npj Genomic Medicine\" --out-dir results/npj-adapt\n"
            "  scifig set adapt .scifig/figure-set.json --journal \"Nature Medicine\" --journal-profile .scifig/journals/nature-medicine.json --root . --out-dir results/natmed-adapt"
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    set_adapt.add_argument("manifest", help="source figure-set manifest JSON path")
    set_adapt.add_argument("--journal", required=True, help="target journal name or preset key (e.g., Nature, npj Genomic Medicine)")
    set_adapt.add_argument("--journal-profile", help="optional verified journal profile JSON path")
    set_adapt.add_argument("--out-dir", required=True, help="empty output directory for derived contracts, render specs, and figure-set.json")
    set_adapt.add_argument("--root", default=".", help="project root for resolving relative paths in the manifest (default: .)")
    set_adapt.set_defaults(func=_dispatch_orchestration)

    set_audit = set_sub.add_parser(
        "audit",
        help="audit cross-figure palette, purpose, and PDF typography consistency",
        description=(
            "Reads a figure-set manifest and referenced contracts and PDF outputs under --root, "
            "checks palette SHA-256 agreement, purpose consistency, and median PDF font-size "
            "spread across figures, and prints findings JSON to stdout (exits 2 on errors)."
        ),
        epilog=(
            "Examples:\n"
            "  scifig set audit .scifig/figure-set.json --root .\n"
            "  scifig set audit .scifig/figure-set.json --root . --font-size-tolerance-pt 1.5"
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    set_audit.add_argument("manifest", help="figure-set manifest JSON path to audit")
    set_audit.add_argument("--root", default=".", help="project root for resolving relative contract and output paths (default: .)")
    set_audit.add_argument("--font-size-tolerance-pt", type=float, default=1.0, help="allowed spread in median PDF font size across figures in pt (default: 1.0)")
    set_audit.set_defaults(func=_dispatch_orchestration)

    set_eln = set_sub.add_parser(
        "eln-export",
        help="optionally export deterministic SHA-256 figure provenance JSON for external ELNs or reproducibility ledgers",
        description=(
            "Reads a figure-set manifest along with per-figure contracts, manifests, audit reports, "
            "and referenced input/code/output files under --root, then writes a deterministic, "
            "privacy-safe SHA-256 provenance ledger JSON to --out for ELN archival."
        ),
        epilog=(
            "Examples:\n"
            "  scifig set eln-export .scifig/figure-set.json --root .\n"
            "  scifig set eln-export .scifig/figure-set.json --root . --out provenance/eln-figure-provenance.json"
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    set_eln.add_argument("manifest", help="figure-set manifest JSON path")
    set_eln.add_argument("--root", default=".", help="project root for resolving relative artifact paths (default: .)")
    set_eln.add_argument("--out", default=".scifig/eln-figure-provenance.json", help="output provenance JSON path, relative to --root if not absolute (default: .scifig/eln-figure-provenance.json)")
    set_eln.set_defaults(func=_dispatch_orchestration)

    derive = sub.add_parser(
        "derive",
        help="create a medium-specific derivative from one contract/render spec",
        description=(
            "Reads a Figure Contract and render spec, applies medium-specific presentation rules "
            "(manuscript, slides, poster, or web) without changing scientific content or mutating "
            "source files, and writes derived contract/render-spec files to --out-dir."
        ),
        epilog=(
            "Examples:\n"
            "  scifig derive .scifig/figures/fig1/contract.yaml .scifig/figures/fig1/render.yaml --purpose slides --powerpoint --out-dir results/fig1-slides\n"
            "  scifig derive .scifig/figures/fig1/contract.yaml .scifig/figures/fig1/render.yaml --purpose poster --width-in 14.0 --height-in 10.0 --out-dir results/fig1-poster"
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    derive.add_argument("contract", help="source Figure Contract path (YAML or JSON)")
    derive.add_argument("render_spec", help="source render spec path (YAML or JSON)")
    derive.add_argument("--purpose", required=True, choices=["manuscript", "slides", "poster", "web"], help="target medium profile")
    derive.add_argument("--out-dir", required=True, help="output directory for derived contract, render spec, and resized source")
    derive.add_argument("--width-in", type=float, help="optional target width in inches")
    derive.add_argument("--height-in", type=float, help="optional maximum height in inches")
    derive.add_argument("--powerpoint", action="store_true", help="produce SVG + transparent PNG slide specs")
    derive.set_defaults(func=_dispatch_orchestration)

    text = sub.add_parser(
        "text",
        help="generate conservative caption and alt-text drafts",
        description=(
            "Reads a Figure Contract (and any referenced stats.json declared in its statistics "
            "section) and generates conservative caption and alt-text drafts without inventing "
            "unverified statistics. Emits JSON to stdout and optionally writes to --out."
        ),
        epilog=(
            "Examples:\n"
            "  scifig text .scifig/figures/fig1/contract.yaml\n"
            "  scifig text .scifig/figures/fig1/contract.yaml --out .scifig/figures/fig1/text-artifacts.json"
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    text.add_argument("contract", help="source Figure Contract path (YAML or JSON)")
    text.add_argument("--out", help="optional output JSON path for generated caption and alt-text drafts")
    text.set_defaults(func=_dispatch_orchestration)

    pptx = sub.add_parser(
        "pptx",
        help="optional PPTX-native composition from PNG/JPEG figures",
        description=(
            "Reads one or more raster PNG or JPEG figures, fits each figure proportionally onto a "
            "widescreen PowerPoint slide with optional slide titles, and writes the .pptx file to "
            "--out using python-pptx."
        ),
        epilog=(
            "Examples:\n"
            "  scifig pptx results/fig1_slide.png results/fig2_slide.png --out talk/figures.pptx\n"
            "  scifig pptx results/km_os.png results/forest_hr.png --title \"Overall Survival\" --title \"Hazard Ratios\" --out talk/oncology_deck.pptx"
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    pptx.add_argument("figures", nargs="+", help="one or more PNG or JPEG figure paths (one slide per figure)")
    pptx.add_argument("--out", required=True, help="output PowerPoint (.pptx) file path")
    pptx.add_argument("--title", action="append", default=[], help="optional slide title; repeat in figure order for multiple slides")
    pptx.set_defaults(func=_dispatch_orchestration)

    journal = sub.add_parser(
        "journal",
        help="journal-profile verification workflow",
        description=(
            "Inspect Fignimble journal presets, proportionally resize native literal-coordinate "
            "Fignimble scripts, and initialize, validate, or provenance-verify journal profile "
            "JSON files without self-claiming verification."
        ),
        epilog=(
            "Examples:\n"
            "  scifig journal list\n"
            "  scifig journal resolve \"npj Genomic Medicine\" --out .scifig/journals/npj-genmed.json\n"
            "  scifig journal init \"Nature Medicine\" --out .scifig/journals/nature-medicine.json\n"
            "  scifig journal verify .scifig/journals/nature-medicine.json --source https://www.nature.com/nm/authors --accessed-at 2026-12-01 --requirements-json reqs.json"
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    journal_sub = journal.add_subparsers(dest="journal_command", required=True)

    journal_list = journal_sub.add_parser(
        "list",
        help="list available upstream and local Fignimble presets",
        description=(
            "Reads bundled local journal preset JSON definitions and any installed upstream "
            "Fignimble presets, then prints the merged preset dictionary as JSON to stdout."
        ),
        epilog=(
            "Examples:\n"
            "  scifig journal list"
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    journal_list.set_defaults(func=_dispatch_orchestration)

    journal_resolve = journal_sub.add_parser(
        "resolve",
        help="resolve a preset without claiming verification",
        description=(
            "Resolves a journal name or alias against bundled/upstream presets, prints documented "
            "guidance and provisional rendering defaults as JSON (status='estimated'), and "
            "optionally writes a starter profile JSON to --out."
        ),
        epilog=(
            "Examples:\n"
            "  scifig journal resolve \"npj Genomic Medicine\"\n"
            "  scifig journal resolve \"npj Oncology\" --out .scifig/journals/npj-oncology.json"
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    journal_resolve.add_argument("journal", help="journal name, alias, or preset key (e.g., Nature, npj Genomic Medicine)")
    journal_resolve.add_argument("--out", help="optional output path to write an estimated starter journal profile JSON")
    journal_resolve.set_defaults(func=_dispatch_orchestration)

    journal_resize = journal_sub.add_parser(
        "resize",
        help="make a new native source with explicit proportional geometry",
        description=(
            "Reads a literal-coordinate native Fignimble Python script, scales Figure and panel "
            "millimeter coordinates proportionally to --width-mm (clamped by optional "
            "--max-height-mm) while keeping font sizes, linewidths, and data unchanged, and writes "
            "a new script to --out."
        ),
        epilog=(
            "Examples:\n"
            "  scifig journal resize fig_main.py --width-mm 88 --out fig_main_singlecol.py\n"
            "  scifig journal resize fig_main.py --width-mm 180 --max-height-mm 120 --out fig_main_doublecol.py"
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    journal_resize.add_argument("figure", help="source native Fignimble Python script path")
    journal_resize.add_argument("--width-mm", type=float, required=True, help="target canvas width in millimeters")
    journal_resize.add_argument("--max-height-mm", type=float, help="optional maximum canvas height in millimeters for proportional clamping")
    journal_resize.add_argument("--out", required=True, help="output path for the newly created resized Fignimble script")
    journal_resize.set_defaults(func=_dispatch_orchestration)

    journal_init = journal_sub.add_parser(
        "init",
        help="create an estimated journal-profile skeleton JSON",
        description=(
            "Creates a new journal profile JSON skeleton marked status='estimated' with empty "
            "sources and requirements, and writes it to --out. Use before populating verified "
            "publisher requirements with journal verify."
        ),
        epilog=(
            "Examples:\n"
            "  scifig journal init \"Nature Medicine\" --out .scifig/journals/nature-medicine.json"
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    journal_init.add_argument("journal", help="target journal display name (e.g., Nature Medicine)")
    journal_init.add_argument("--out", required=True, help="output journal profile JSON path")
    journal_init.set_defaults(func=_dispatch_orchestration)

    journal_validate = journal_sub.add_parser(
        "validate",
        help="validate structure and provenance of a journal profile JSON",
        description=(
            "Reads a journal profile JSON file, validates schema_version, status, and required "
            "verification fields (official sources, YYYY-MM-DD accessed_at, and requirements), "
            "prints validation findings as JSON to stdout, and exits 2 on errors."
        ),
        epilog=(
            "Examples:\n"
            "  scifig journal validate .scifig/journals/nature-medicine.json"
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    journal_validate.add_argument("profile", help="journal profile JSON path to validate")
    journal_validate.set_defaults(func=_dispatch_orchestration)

    journal_verify = journal_sub.add_parser(
        "verify",
        help="mark verified only after official guidance was reviewed",
        description=(
            "Reads an existing journal profile JSON and a verified --requirements-json file, "
            "records official --source references and --accessed-at date, validates completeness, "
            "and updates the profile file in place to status='verified' (exits 2 if invalid)."
        ),
        epilog=(
            "Examples:\n"
            "  scifig journal verify .scifig/journals/nature-medicine.json --source https://www.nature.com/nm/authors --accessed-at 2026-12-01 --requirements-json .scifig/journals/natmed-reqs.json"
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    journal_verify.add_argument("profile", help="existing journal profile JSON path to update in place")
    journal_verify.add_argument("--source", action="append", required=True, help="official journal author-guidelines URL or citation; repeat for multiple sources")
    journal_verify.add_argument("--accessed-at", required=True, help="access date for official guidance in YYYY-MM-DD format")
    journal_verify.add_argument("--requirements-json", required=True, help="JSON file containing a non-empty verified requirements object")
    journal_verify.set_defaults(func=_dispatch_orchestration)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="scifig",
        description="Figure-set, derivative, caption, PowerPoint, and journal-profile orchestration CLI.",
        epilog=(
            "Examples:\n"
            "  scifig set init paper-main fig1/contract.yaml fig2/contract.yaml --purpose manuscript\n"
            "  scifig derive fig1/contract.yaml fig1/render.yaml --purpose slides --powerpoint --out-dir results/slides\n"
            "  scifig text fig1/contract.yaml --out fig1/text-artifacts.json\n"
            "  scifig journal list"
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    sub = parser.add_subparsers(dest="command", required=True)
    register_orchestration_subparsers(sub)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(None if argv is None else list(argv))
    try:
        return int(_dispatch_orchestration(args))
    except (
        FileNotFoundError,
        ValueError,
        KeyError,
        TypeError,
        RuntimeError,
        yaml.YAMLError,
        OSError,
    ) as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 2
