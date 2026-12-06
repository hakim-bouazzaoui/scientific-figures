"""CLI subcommands for ``scifig compose build`` and ``scifig compose inspect-anchors``."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from .adapters import detect_svg_backend, get_panel_adapter
from .spec import build_composite_from_spec


def inspect_panel_anchors(
    svg_path: str | Path,
    *,
    backend: str = "auto",
    anchors_path: str | Path | None = None,
) -> dict[str, Any]:
    """Inspect a panel SVG and return its detected backend, viewBox, anchors, and metadata."""
    path = Path(svg_path)
    resolved_backend = detect_svg_backend(path) if backend == "auto" else backend
    adapter = get_panel_adapter(resolved_backend)
    prepared = adapter.prepare(path, panel_id=path.stem, anchors_path=anchors_path)
    return {
        "path": str(path),
        "backend": prepared.backend,
        "viewbox": list(prepared.viewbox),
        "width_pt": prepared.width_pt,
        "height_pt": prepared.height_pt,
        "anchors": prepared.anchors,
        "metadata": prepared.metadata,
    }


def _configure_compose_subcommands(compose_parser: argparse.ArgumentParser) -> None:
    sub = compose_parser.add_subparsers(dest="compose_command", required=True)

    p_build = sub.add_parser("build", help="Build a pure-vector composite plate from compose.yaml.")
    p_build.add_argument("spec", help="Path to compose.yaml specification file.")
    p_build.add_argument("--out-dir", required=True, help="Output directory for composite plate and modules.")
    p_build.add_argument("--stem", default=None, help="Optional filename stem overriding figure_id.")
    p_build.add_argument(
        "--format",
        dest="formats",
        action="append",
        choices=["svg", "pdf", "png"],
        default=None,
        help="Output format(s) to generate (repeatable; overrides compose.yaml).",
    )
    p_build.add_argument("--dpi", type=int, default=None, help="Raster export DPI override.")
    p_build.add_argument("--no-modules", action="store_true", help="Disable standalone constitutive module exports.")
    p_build.add_argument("--qc", action="store_true", help="Run scifig.qc audits on rendered outputs.")
    p_build.add_argument("--strict-qc", action="store_true", help="Exit 2 if any QC finding is reported.")
    p_build.add_argument("--editorial-qc", action="store_true", help="Enable editorial QC checks.")
    p_build.add_argument("--check-parity", action="store_true", help="Enable cross-format parity checks.")

    p_inspect = sub.add_parser(
        "inspect-anchors",
        help="Inspect station/slot anchors and metadata embedded in a panel SVG.",
    )
    p_inspect.add_argument("svg", help="Path to SVG file to inspect.")
    p_inspect.add_argument(
        "--backend",
        default="auto",
        choices=["auto", "r-svglite", "nf-metro", "matplotlib", "plotnine", "raw-svg"],
        help="Panel backend parser (default: auto-detect).",
    )
    p_inspect.add_argument("--anchors", default=None, help="Optional sidecar anchors.json manifest.")


def register_compose_subparser(subparsers: Any) -> argparse.ArgumentParser:
    """Register the ``compose`` subcommand tree on an argparse subparsers collection."""
    compose_parser = subparsers.add_parser(
        "compose",
        help="Pure-vector multi-backend SVG plate composition and anchor inspection.",
    )
    _configure_compose_subcommands(compose_parser)
    return compose_parser


def dispatch_compose(args: argparse.Namespace) -> int:
    """Execute a parsed ``scifig compose`` command and print JSON output to stdout."""
    subcmd = getattr(args, "compose_command", None)
    if subcmd == "build":
        run_qc = bool(args.qc or args.strict_qc or args.editorial_qc or args.check_parity)
        result = build_composite_from_spec(
            args.spec,
            out_dir=args.out_dir,
            stem=args.stem,
            formats=args.formats,
            dpi=args.dpi,
            export_modules=False if args.no_modules else None,
            run_qc=True if run_qc else None,
            editorial_qc=True if args.editorial_qc else None,
            check_parity=True if args.check_parity else None,
        )
        print(json.dumps(result, indent=2, ensure_ascii=False))
        if args.strict_qc and result.get("qc_findings_count", 0) > 0:
            return 2
        return 0

    if subcmd == "inspect-anchors":
        payload = inspect_panel_anchors(
            args.svg,
            backend=args.backend,
            anchors_path=args.anchors,
        )
        print(json.dumps(payload, indent=2, ensure_ascii=False))
        return 0

    raise ValueError(f"Unknown compose subcommand: {subcmd!r}")


def main(argv: list[str] | None = None) -> int:
    """Standalone module entrypoint supporting ``python -m scifig.compose.cli build|inspect-anchors``."""
    raw_argv = list(sys.argv[1:] if argv is None else argv)
    if raw_argv and raw_argv[0] == "compose":
        raw_argv = raw_argv[1:]
    parser = argparse.ArgumentParser(prog="scifig compose")
    _configure_compose_subcommands(parser)
    args = parser.parse_args(raw_argv)
    return dispatch_compose(args)


if __name__ == "__main__":
    raise SystemExit(main())


__all__ = [
    "dispatch_compose",
    "inspect_panel_anchors",
    "main",
    "register_compose_subparser",
]
