"""CLI for paper/presentation-level orchestration."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Sequence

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
    set_cmd = sub.add_parser("set", help="figure-set manifest and consistency audit")
    set_sub = set_cmd.add_subparsers(dest="set_command", required=True)
    set_init = set_sub.add_parser("init")
    set_init.add_argument("set_id")
    set_init.add_argument("contracts", nargs="+")
    set_init.add_argument("--purpose")
    set_init.add_argument("--output", action="append", default=[], help="figure_id=path; repeat for multiple outputs")
    set_init.add_argument("--out", default=".scifig/figure-set.json")
    set_init.set_defaults(func=_dispatch_orchestration)
    set_adapt = set_sub.add_parser("adapt", help="plan non-destructive journal derivatives of native Fignimble figures")
    set_adapt.add_argument("manifest")
    set_adapt.add_argument("--journal", required=True)
    set_adapt.add_argument("--journal-profile")
    set_adapt.add_argument("--out-dir", required=True)
    set_adapt.add_argument("--root", default=".")
    set_adapt.set_defaults(func=_dispatch_orchestration)
    set_audit = set_sub.add_parser("audit")
    set_audit.add_argument("manifest")
    set_audit.add_argument("--root", default=".")
    set_audit.add_argument("--font-size-tolerance-pt", type=float, default=1.0)
    set_audit.set_defaults(func=_dispatch_orchestration)
    set_eln = set_sub.add_parser(
        "eln-export",
        help="optionally export deterministic SHA-256 figure provenance JSON for external ELNs or reproducibility ledgers",
    )
    set_eln.add_argument("manifest")
    set_eln.add_argument("--root", default=".")
    set_eln.add_argument("--out", default=".scifig/eln-figure-provenance.json")
    set_eln.set_defaults(func=_dispatch_orchestration)

    derive = sub.add_parser("derive", help="create a medium-specific derivative from one contract/render spec")
    derive.add_argument("contract")
    derive.add_argument("render_spec")
    derive.add_argument("--purpose", required=True, choices=["manuscript", "slides", "poster", "web"])
    derive.add_argument("--out-dir", required=True)
    derive.add_argument("--width-in", type=float)
    derive.add_argument("--height-in", type=float)
    derive.add_argument("--powerpoint", action="store_true", help="produce SVG + transparent PNG slide specs")
    derive.set_defaults(func=_dispatch_orchestration)

    text = sub.add_parser("text", help="generate conservative caption and alt-text drafts")
    text.add_argument("contract")
    text.add_argument("--out")
    text.set_defaults(func=_dispatch_orchestration)

    pptx = sub.add_parser("pptx", help="optional PPTX-native composition from PNG/JPEG figures")
    pptx.add_argument("figures", nargs="+")
    pptx.add_argument("--out", required=True)
    pptx.add_argument("--title", action="append", default=[])
    pptx.set_defaults(func=_dispatch_orchestration)

    journal = sub.add_parser("journal", help="journal-profile verification workflow")
    journal_sub = journal.add_subparsers(dest="journal_command", required=True)
    journal_list = journal_sub.add_parser("list", help="list available upstream and local Fignimble presets")
    journal_list.set_defaults(func=_dispatch_orchestration)
    journal_resolve = journal_sub.add_parser("resolve", help="resolve a preset without claiming verification")
    journal_resolve.add_argument("journal")
    journal_resolve.add_argument("--out")
    journal_resolve.set_defaults(func=_dispatch_orchestration)
    journal_resize = journal_sub.add_parser("resize", help="make a new native source with explicit proportional geometry")
    journal_resize.add_argument("figure")
    journal_resize.add_argument("--width-mm", type=float, required=True)
    journal_resize.add_argument("--max-height-mm", type=float)
    journal_resize.add_argument("--out", required=True)
    journal_resize.set_defaults(func=_dispatch_orchestration)
    journal_init = journal_sub.add_parser("init")
    journal_init.add_argument("journal")
    journal_init.add_argument("--out", required=True)
    journal_init.set_defaults(func=_dispatch_orchestration)
    journal_validate = journal_sub.add_parser("validate")
    journal_validate.add_argument("profile")
    journal_validate.set_defaults(func=_dispatch_orchestration)
    journal_verify = journal_sub.add_parser("verify", help="mark verified only after official guidance was reviewed")
    journal_verify.add_argument("profile")
    journal_verify.add_argument("--source", action="append", required=True)
    journal_verify.add_argument("--accessed-at", required=True)
    journal_verify.add_argument("--requirements-json", required=True)
    journal_verify.set_defaults(func=_dispatch_orchestration)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="scifig", description="Figure-set and presentation orchestration")
    sub = parser.add_subparsers(dest="command", required=True)
    register_orchestration_subparsers(sub)
    return parser


def main(argv: Sequence[str]) -> int:
    args = _parser().parse_args(list(argv))
    return _dispatch_orchestration(args)
