"""Command-line interface for contracts, routing, QC, and reproducibility."""

from __future__ import annotations

import argparse
from copy import deepcopy
import csv
import json
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Sequence

import yaml

from .adapters import execute_adapter_plan, plan_adapter, write_adapter_plan
from .biocartoon_cli import acquire_biocartoon_asset
from .assets import (
    audit_asset_manifest,
    load_asset_manifest,
    register_bioicon,
    register_biocartoon_asset,
    search_bioicons,
)
from .contract import (
    ContractValidationError,
    contract_warnings,
    load_contract,
    new_contract,
    save_contract,
)
from .export import set_png_dpi, svg_to_embedded_pdf
from .layout import audit_alignment_manifest
from .manifest import (
    audit_figure_manifest,
    build_figure_manifest,
    load_manifest,
    package_figure,
    write_manifest,
)
from .orchestration_cli import register_orchestration_subparsers
from .palette import (
    audit_palette_contracts,
    audit_palette_lock,
    bind_palette_to_contract,
    freeze_paper_palette,
    load_paper_palette,
    thaw_paper_palette,
)
from .preview import build_figure_preview
from .qc import (
    audit_accessibility_contract,
    audit_against_journal_profile,
    audit_color_set,
    audit_outputs,
    audit_statistics_contract,
    findings_summary,
    write_audit_report,
)
from .compose.cli import dispatch_compose, register_compose_subparser
from .r.cli import dispatch_r, register_r_subparser
from .registry import route_renderer
from .render_spec import RenderSpecValidationError, load_render_spec, save_render_spec
from .stats_cli import register_stats_subparsers
from .templates import (
    bind_stats_to_contract,
    get_template_details,
    init_template,
    list_templates,
)


_COLUMN_SHORTHAND_KEYS: tuple[str, ...] = (
    "group",
    "subgroup",
    "value",
    "x",
    "y",
    "replicate",
    "subject",
    "state",
    "dose",
    "response",
    "duration",
    "event",
    "label",
)


def _json_print(payload: Any) -> None:
    print(json.dumps(payload, indent=2, ensure_ascii=False))


def _exit_for_findings(
    findings: list[dict[str, Any]],
    *,
    strict: bool = False,
) -> int:
    severities = {"error", "warning"} if strict else {"error"}
    return 2 if any(item.get("severity") in severities for item in findings) else 0


def _normalize_cli_delimiter(raw: str | None) -> str | None:
    if raw is None:
        return None
    token = str(raw)
    if token in {"\\t", "tab", "TAB"}:
        return "\t"
    if token in {"comma", "COMMA"}:
        return ","
    return token


def _extract_column_map(args: argparse.Namespace) -> dict[str, str]:
    mapping: dict[str, str] = {}
    for raw_pair in getattr(args, "col_mappings", []) or []:
        text = str(raw_pair)
        if "=" not in text:
            raise ValueError(
                f"invalid --col mapping {text!r}; expected CANONICAL=COLUMN (e.g. --col value=foci_count)"
            )
        canonical, actual = text.split("=", 1)
        canonical = canonical.strip()
        actual = actual.strip()
        if not canonical or not actual:
            raise ValueError(
                f"invalid --col mapping {text!r}; both canonical and source column names must be non-empty"
            )
        mapping[canonical] = actual
    for key in _COLUMN_SHORTHAND_KEYS:
        val = getattr(args, f"col_{key}", None)
        if val is not None and str(val).strip():
            mapping[key] = str(val).strip()
    return mapping


def _extract_extra_options(args: argparse.Namespace) -> dict[str, Any]:
    extras: dict[str, Any] = {}
    for raw_pair in getattr(args, "extra_opts", []) or []:
        text = str(raw_pair)
        if "=" not in text:
            raise ValueError(
                f"invalid --opt entry {text!r}; expected KEY=VALUE (e.g. --opt show_risk_table=true)"
            )
        key, raw_val = text.split("=", 1)
        key = key.strip()
        if not key:
            raise ValueError(f"invalid --opt entry {text!r}; key must be non-empty")
        val_clean = raw_val.strip()
        if val_clean == "":
            extras[key] = ""
        else:
            extras[key] = yaml.safe_load(val_clean)
    return extras


def _add_template_render_options(
    parser: argparse.ArgumentParser,
    *,
    include_init_flags: bool = False,
    include_render_flags: bool = False,
) -> None:
    parser.add_argument(
        "--stats",
        help="path to validated stats.json (auto-binds stats metadata and plots significance annotations)",
    )
    parser.add_argument(
        "--col",
        action="append",
        default=[],
        dest="col_mappings",
        metavar="CANONICAL=COLUMN",
        help="map a template column name to a column in your data file (repeatable), e.g. --col value=foci_count",
    )
    for key in _COLUMN_SHORTHAND_KEYS:
        parser.add_argument(
            f"--{key}",
            dest=f"col_{key}",
            metavar="COLUMN",
            help=f"map template '{key}' column to COLUMN in your TSV/CSV",
        )
    parser.add_argument(
        "--opt",
        action="append",
        default=[],
        dest="extra_opts",
        metavar="KEY=VALUE",
        help="set any template render option from 'scifig template show <id> --human' (e.g. --opt show_risk_table=true)",
    )
    parser.add_argument("--xlabel", help="custom X-axis label")
    parser.add_argument("--ylabel", help="custom Y-axis label")
    parser.add_argument("--title", help="optional plot title")
    parser.add_argument(
        "--error-bar",
        help="explicit uncertainty bar label/summary (SD, SEM, IQR, CI95, CI, range, none)",
    )
    parser.add_argument(
        "--annotation-style",
        choices=["explicit_p", "stars", "none"],
        help="p-value annotation style (default: explicit_p; survival/oncology reject stars)",
    )
    parser.add_argument("--palette", help="path to paper-palette.yaml for semantic colors")
    parser.add_argument(
        "--formats",
        nargs="+",
        metavar="FMT",
        help="output format(s) to generate, e.g. --formats pdf svg png",
    )
    parser.add_argument(
        "--delimiter",
        help="input table delimiter ('\\t'/tab or ','/comma; auto-detected for .csv)",
    )
    parser.add_argument("--width-in", type=float, help="output width in inches")
    parser.add_argument("--height-in", type=float, help="output height in inches")
    parser.add_argument("--dpi", type=int, help="raster output resolution in DPI (e.g. 300)")
    parser.add_argument(
        "--domain-profile",
        help="optional domain profile (e.g. biomedical, or 'none' to opt out)",
    )

    if include_init_flags:
        parser.add_argument(
            "--execute",
            action="store_true",
            help="immediately render the scaffolded figure after creating contract.yaml and render.yaml",
        )
        parser.add_argument(
            "--preview",
            action="store_true",
            help="after rendering, build preview.png and offline HTML5 preview.html QC inspector",
        )
        parser.add_argument(
            "--ansi",
            action="store_true",
            help="print a 24-bit ANSI terminal preview when --preview is enabled",
        )

    if include_render_flags:
        parser.add_argument(
            "--font-size",
            type=float,
            help="override base font size in pt for Matplotlib templates",
        )
        parser.add_argument(
            "--write-back",
            action="store_true",
            help="persist supplied CLI overrides back into the render spec (and --contract if passed)",
        )
        parser.add_argument(
            "--preview",
            action="store_true",
            help="generate preview.png and offline HTML5 preview.html after rendering",
        )
        parser.add_argument(
            "--preview-html",
            help="custom output path for the HTML5 preview inspector",
        )
        parser.add_argument(
            "--preview-ansi",
            action="store_true",
            help="generate preview and print a 24-bit ANSI art thumbnail to stderr",
        )

    if include_init_flags or include_render_flags:
        preview_group = parser.add_mutually_exclusive_group()
        preview_group.add_argument(
            "--open",
            dest="preview_open",
            action="store_true",
            help="open the HTML5 preview in the desktop viewer when available",
        )
        preview_group.add_argument(
            "--no-open",
            dest="preview_no_open",
            action="store_true",
            help="do not launch a desktop viewer when building a preview",
        )


def _cmd_plan(args: argparse.Namespace) -> int:
    contract = new_contract(
        args.figure_id,
        purpose=args.purpose,
        claim=args.claim,
        outputs=args.outputs,
        figure_type=args.figure_type,
        qc_level=args.qc_level,
    )
    if args.results_question:
        contract["claim"]["results_question"] = args.results_question
    target = Path(args.out) if args.out else Path(".scifig") / "figures" / args.figure_id / "contract.yaml"
    save_contract(contract, target)
    _json_print({"contract": str(target), "warnings": contract_warnings(contract)})
    return 0


def _cmd_validate(args: argparse.Namespace) -> int:
    try:
        contract = load_contract(args.contract)
    except (
        ContractValidationError,
        ValueError,
        TypeError,
        FileNotFoundError,
        yaml.YAMLError,
        OSError,
    ) as exc:
        _json_print({"valid": False, "error": str(exc)})
        return 2
    warnings = contract_warnings(contract)
    _json_print({"valid": True, "figure_id": contract["figure_id"], "warnings": warnings})
    return 0


def _cmd_route(args: argparse.Namespace) -> int:
    contract = load_contract(args.contract) if args.contract else None
    renderer = (contract or {}).get("renderer") or {}
    figure_type = args.figure_type or renderer.get("figure_type")
    if not figure_type:
        raise ValueError("figure type is required, either positionally or in contract.renderer.figure_type")
    preferred = args.preferred or renderer.get("preferred")
    result = route_renderer(figure_type, preferred=preferred, backend=getattr(args, "backend", None))
    if contract is not None and args.write_back:
        contract["renderer"]["selected"] = result["selected"]["id"]
        contract["renderer"]["selection_reason"] = result["selection_reason"]
        save_contract(contract, args.contract)
        result["contract_updated"] = str(args.contract)
    _json_print(result)
    return 0


def _cmd_palette_validate(args: argparse.Namespace) -> int:
    palette = load_paper_palette(args.palette)
    _json_print({"valid": True, "palette_id": palette["palette_id"], "status": palette["status"]})
    return 0


def _cmd_palette_freeze(args: argparse.Namespace) -> int:
    source, lock, payload = freeze_paper_palette(args.palette, lock_path=args.lock)
    _json_print({"palette": str(source), "lock": str(lock), **payload})
    return 0


def _cmd_palette_thaw(args: argparse.Namespace) -> int:
    source = thaw_paper_palette(args.palette)
    _json_print({"palette": str(source), "status": "draft", "message": "palette may now evolve; old figure snapshots remain reproducible"})
    return 0


def _cmd_palette_check_lock(args: argparse.Namespace) -> int:
    findings = audit_palette_lock(args.palette, args.lock, strict=args.strict)
    _json_print({"ok": not findings, "strict": args.strict, "findings": findings})
    return _exit_for_findings(findings)


def _cmd_palette_bind(args: argparse.Namespace) -> int:
    palette = load_paper_palette(args.palette)
    updated: list[str] = []
    for contract_path in args.contracts:
        contract = load_contract(contract_path)
        bound = bind_palette_to_contract(palette, contract, palette_reference=args.reference or str(args.palette))
        save_contract(bound, contract_path)
        updated.append(str(contract_path))
    _json_print({"palette_id": palette["palette_id"], "updated_contracts": updated})
    return 0


def _cmd_palette_cross(args: argparse.Namespace) -> int:
    palette = load_paper_palette(args.palette)
    contracts = [load_contract(path) for path in args.contracts]
    findings = audit_palette_contracts(palette, contracts, strict=args.strict)
    _json_print({"palette_id": palette["palette_id"], "strict": args.strict, "findings": findings})
    return _exit_for_findings(findings)


def _expand_audit_targets(args: argparse.Namespace) -> list[str]:
    expanded: list[str] = []
    for raw in args.outputs:
        path = Path(raw)
        if path.is_dir():
            preferred_names = (
                "output.pdf",
                "output.svg",
                "output.png",
                "output.tif",
                "output.tiff",
                "figure.pdf",
                "figure.svg",
                "figure.png",
                "figure.tif",
                "figure.tiff",
            )
            found = [path / name for name in preferred_names if (path / name).is_file()]
            if not found:
                found = sorted(
                    p
                    for p in path.iterdir()
                    if p.is_file()
                    and p.suffix.lower() in {".pdf", ".svg", ".png", ".tif", ".tiff"}
                    and not p.name.lower().endswith(".preview.png")
                    and ".qa-collisions." not in p.name.lower()
                )
            if not found:
                raise FileNotFoundError(f"no rendered outputs found in figure directory: {path}")
            expanded.extend(str(p) for p in found)
            if not getattr(args, "contract", None) and (path / "contract.yaml").is_file():
                args.contract = str(path / "contract.yaml")
            if not getattr(args, "stats", None) and (path / "stats.json").is_file():
                args.stats = str(path / "stats.json")
        else:
            expanded.append(raw)
    return expanded


def _cmd_audit(args: argparse.Namespace) -> int:
    targets = _expand_audit_targets(args)
    report = audit_outputs(
        targets,
        qa_dir=args.qa_dir,
        min_dpi=args.min_dpi,
        editorial=bool(getattr(args, "editorial", False)),
        check_parity=bool(getattr(args, "check_parity", False)),
    )
    findings: list[dict[str, Any]] = []
    for item in report["reports"]:
        findings.extend(item.get("findings", []))

    if args.journal_profile:
        profile = json.loads(
            Path(args.journal_profile).read_text(encoding="utf-8")
        )
        journal_compliance = audit_against_journal_profile(
            report["reports"], profile
        )
        report["journal_compliance"] = journal_compliance
        findings.extend(journal_compliance["findings"])

    if args.geometry:
        geometry = json.loads(Path(args.geometry).read_text(encoding="utf-8"))
        alignment_findings = audit_alignment_manifest(
            geometry,
            tolerance_pt=args.alignment_tolerance_pt,
            strict=args.strict,
        )
        report["alignment"] = {
            "tolerance_pt": args.alignment_tolerance_pt,
            "strict": args.strict,
            "findings": alignment_findings,
        }
        findings.extend(alignment_findings)

    if args.palette:
        palette = load_paper_palette(args.palette)
        color_accessibility = audit_color_set(
            palette["semantic"],
            background=args.background,
            min_contrast=args.min_contrast,
            min_delta_e=args.min_delta_e,
        )
        report["color_accessibility"] = color_accessibility
        findings.extend(color_accessibility["findings"])

    if args.contract:
        loaded_contract = load_contract(args.contract)
        contract_accessibility = audit_accessibility_contract(loaded_contract)
        report["contract_accessibility"] = contract_accessibility
        findings.extend(contract_accessibility["findings"])

        stats_payload = None
        if getattr(args, "stats", None):
            from .stats.schema import load_stats_result

            stats_payload = load_stats_result(args.stats)
        if getattr(args, "project_root", None):
            project_root = str(args.project_root)
        else:
            raw_stats_section = loaded_contract.get("statistics")
            stats_ref = (
                (raw_stats_section.get("stats_file") or raw_stats_section.get("results_file"))
                if isinstance(raw_stats_section, dict)
                else None
            )
            contract_dir = Path(args.contract).resolve().parent
            if isinstance(stats_ref, str) and stats_ref.strip():
                candidate_cwd = Path(stats_ref.strip())
                candidate_dir = contract_dir / stats_ref.strip()
                if candidate_cwd.is_file() and not candidate_dir.is_file():
                    project_root = "."
                else:
                    project_root = str(contract_dir)
            else:
                project_root = "."
        statistics_audit = audit_statistics_contract(
            loaded_contract,
            project_root=project_root,
            stats_payload=stats_payload,
        )
        report["contract_statistics"] = statistics_audit
        findings.extend(statistics_audit["findings"])

    report["strict"] = args.strict
    report["editorial"] = bool(getattr(args, "editorial", False))
    report["check_parity"] = bool(getattr(args, "check_parity", False))
    report["summary"] = findings_summary([{"findings": findings}])
    if args.report:
        write_audit_report(report, args.report)
    _json_print(report)
    return _exit_for_findings(findings, strict=args.strict)


def _cmd_export_svg(args: argparse.Namespace) -> int:
    pdf_out = svg_to_embedded_pdf(
        args.svg,
        args.pdf,
        units_per_mm=args.units_per_mm,
    )
    png_out: str | None = None
    if args.png:
        import pymupdf

        png_target = Path(args.png)
        png_target.parent.mkdir(parents=True, exist_ok=True)
        with pymupdf.open(pdf_out) as doc:
            doc[0].get_pixmap(dpi=args.dpi, alpha=False).save(png_target)
        set_png_dpi(png_target, args.dpi)
        png_out = str(png_target)
    _json_print({"pdf": str(pdf_out), "png": png_out, "dpi": args.dpi})
    return 0


def _cmd_manifest(args: argparse.Namespace) -> int:
    payload = build_figure_manifest(
        args.contract,
        renderer_id=args.renderer,
        input_files=args.input,
        code_files=args.code,
        output_files=args.output,
        stats_files=args.stats,
        palette_path=args.palette,
        project_root=args.project_root,
        command=args.command,
        renderer_version=args.renderer_version,
        extra_packages=args.package,
        fignimble_report=args.fignimble_report,
        biocartoon_manifest=args.biocartoon_manifest,
        include_r=bool(getattr(args, "include_r", False)),
    )
    target = Path(args.write) if args.write else Path(".scifig") / "figures" / payload["figure_id"] / "manifest.json"
    write_manifest(payload, target)
    _json_print({"manifest": str(target), "figure_id": payload["figure_id"]})
    return 0


def _cmd_repro_check(args: argparse.Namespace) -> int:
    manifest = load_manifest(args.manifest)
    reasons = audit_figure_manifest(manifest, project_root=args.project_root)
    _json_print({"ok": not reasons, "reasons": reasons})
    return 2 if reasons else 0


def _cmd_package(args: argparse.Namespace) -> int:
    out = package_figure(args.contract, args.manifest, args.out, project_root=args.project_root)
    _json_print({"package": str(out)})
    return 0


def _resolve_contract_palette(
    contract: dict[str, Any],
    contract_path: str | Path,
    *,
    cwd: str | Path | None = None,
) -> Path | None:
    style = contract.get("style") or {}
    if not isinstance(style, dict):
        return None
    ref = style.get("paper_palette")
    palette_id = style.get("paper_palette_id")
    if not ref and not palette_id:
        return None
    contract_dir = Path(contract_path).resolve().parent
    project_root = Path(cwd).resolve() if cwd else Path.cwd().resolve()
    search_dirs: list[Path] = []
    for base in (
        contract_dir,
        project_root,
        *list(contract_dir.parents)[:3],
    ):
        if base not in search_dirs:
            search_dirs.append(base)
    if ref:
        raw = Path(str(ref))
        candidates = [raw] if raw.is_absolute() else [*(base / raw for base in search_dirs), raw]
        for candidate in candidates:
            if candidate.is_file():
                return candidate.resolve()
    for base in search_dirs:
        candidate = base / "paper-palette.yaml"
        if not candidate.is_file():
            continue
        if palette_id:
            try:
                loaded = load_paper_palette(candidate)
            except (ValueError, TypeError):
                continue
            if loaded.get("palette_id") != palette_id:
                continue
        return candidate.resolve()
    return None


def _resolve_contract_stats(
    contract: dict[str, Any],
    contract_path: str | Path,
    *,
    cwd: str | Path | None = None,
) -> str | None:
    stats_sec = contract.get("statistics")
    if not isinstance(stats_sec, dict):
        return None
    ref = stats_sec.get("stats_file") or stats_sec.get("results_file")
    if not (isinstance(ref, str) and ref.strip()):
        return None
    raw = Path(ref.strip())
    if raw.is_absolute():
        return str(raw)
    base_cwd = Path(cwd) if cwd else Path(".")
    if (base_cwd / raw).is_file():
        return str(raw)
    contract_rel = Path(contract_path).resolve().parent / raw
    if contract_rel.is_file():
        return str(contract_rel)
    return str(raw)


def _attach_cli_preview(
    target: str | Path,
    *,
    contract: str | Path | None = None,
    stats: str | Path | None = None,
    html_out: str | Path | None = None,
    dpi: int = 220,
    open_viewer: str = "auto",
    ansi: bool = False,
    ansi_width: int = 72,
) -> dict[str, Any]:
    preview_res = build_figure_preview(
        target,
        contract=contract,
        stats=stats,
        html_out=html_out,
        dpi=dpi,
        open_viewer=open_viewer,
        ansi=ansi,
        ansi_width=ansi_width,
    )
    ansi_art = preview_res.pop("ansi_preview", None)
    if ansi_art:
        print(ansi_art, file=sys.stderr)
        preview_res["ansi_preview_lines"] = len(ansi_art.splitlines())
    return preview_res


def _cmd_render(args: argparse.Namespace) -> int:
    spec = deepcopy(load_render_spec(args.spec))
    options = spec.setdefault("options", {})
    inputs = spec.setdefault("inputs", {})
    output = spec.setdefault("output", {})

    columns_map = _extract_column_map(args)
    if columns_map:
        existing_cols = dict(options.get("columns") or {})
        existing_cols.update(columns_map)
        options["columns"] = existing_cols
    extra_opts = _extract_extra_options(args)
    if extra_opts:
        options.update(extra_opts)
    if getattr(args, "xlabel", None) is not None:
        options["xlabel"] = str(args.xlabel)
    if getattr(args, "ylabel", None) is not None:
        options["ylabel"] = str(args.ylabel)
    if getattr(args, "title", None) is not None:
        options["title"] = str(args.title)
    if getattr(args, "error_bar", None) is not None:
        eb = str(args.error_bar).strip()
        if eb.casefold() != "none":
            options["error_bar"] = eb
    if getattr(args, "annotation_style", None) is not None:
        options["annotation_style"] = str(args.annotation_style)
    if getattr(args, "delimiter", None) is not None:
        norm_delim = _normalize_cli_delimiter(args.delimiter)
        if norm_delim is not None:
            options["delimiter"] = norm_delim
    if getattr(args, "font_size", None) is not None:
        options["font_size"] = float(args.font_size)
    if getattr(args, "domain_profile", None) is not None:
        dp = str(args.domain_profile).strip()
        options["domain_profile"] = None if dp.casefold() == "none" else dp
    if getattr(args, "formats", None):
        cleaned_formats = [str(f).strip().lower().lstrip(".") for f in args.formats if str(f).strip()]
        if cleaned_formats:
            output["formats"] = cleaned_formats
    if getattr(args, "width_in", None) is not None:
        output["width_in"] = float(args.width_in)
    if getattr(args, "height_in", None) is not None:
        output["height_in"] = float(args.height_in)
    if getattr(args, "dpi", None) is not None:
        output["dpi"] = int(args.dpi)
    if getattr(args, "stats", None) is not None:
        inputs["stats"] = str(args.stats)
        options["stats"] = str(args.stats)
    if getattr(args, "palette", None) is not None:
        pal_path = Path(args.palette)
        options["palette_path"] = str(pal_path.resolve()) if pal_path.is_file() else str(args.palette)

    contract: dict[str, Any] | None = None
    if args.contract:
        contract = load_contract(args.contract)
        selected = (contract.get("renderer") or {}).get("selected")
        if selected and selected != spec["renderer_id"] and not args.allow_renderer_override:
            raise ValueError(
                f"render spec renderer {spec['renderer_id']!r} differs from contract-selected renderer {selected!r}; "
                "use --allow-renderer-override only for a deliberate exception"
            )
        if not options.get("palette_path"):
            bound_palette = _resolve_contract_palette(contract, args.contract, cwd=args.cwd)
            if bound_palette is not None:
                options["palette_path"] = str(bound_palette)
        if "domain_profile" not in options:
            contract_style = contract.get("style") or {}
            if isinstance(contract_style, dict) and contract_style.get("domain_profile"):
                options["domain_profile"] = str(contract_style["domain_profile"])
        if not inputs.get("stats") and not options.get("stats"):
            resolved_stats = _resolve_contract_stats(contract, args.contract, cwd=args.cwd)
            if resolved_stats is not None:
                options["stats"] = resolved_stats

    if getattr(args, "write_back", False):
        save_render_spec(spec, args.spec)
        if args.contract and contract is not None:
            stats_arg = getattr(args, "stats", None) or options.get("stats")
            if stats_arg or getattr(args, "error_bar", None) or getattr(args, "annotation_style", None):
                if stats_arg:
                    contract = bind_stats_to_contract(
                        contract,
                        stats_arg,
                        template_id=options.get("template_id") or spec.get("figure_type"),
                        error_bar_type=getattr(args, "error_bar", None),
                        annotation_style=getattr(args, "annotation_style", None),
                    )
                else:
                    stats_sec = dict(contract.get("statistics") or {})
                    if getattr(args, "error_bar", None):
                        stats_sec["error_bar_type"] = str(args.error_bar).strip().upper()
                    if getattr(args, "annotation_style", None):
                        stats_sec["annotation_style"] = str(args.annotation_style)
                    contract["statistics"] = stats_sec
            if getattr(args, "formats", None):
                valid_contract_fmts = {"pdf", "svg", "png", "tif", "tiff", "pptx", "drawio", "mp4", "webm"}
                chosen = [f for f in (output.get("formats") or []) if f in valid_contract_fmts]
                if chosen:
                    contract["outputs"] = chosen
            if getattr(args, "palette", None) and Path(args.palette).is_file():
                pal_payload = load_paper_palette(args.palette)
                if pal_payload.get("status") == "frozen":
                    contract = bind_palette_to_contract(
                        pal_payload,
                        contract,
                        palette_reference=str(Path(args.palette).resolve()),
                    )
            save_contract(contract, args.contract)

    out_dir = Path(args.out_dir) if args.out_dir else Path(".scifig") / "render-plans" / Path(args.spec).stem
    plan = plan_adapter(spec, out_dir)
    plan_path = Path(args.plan_out) if args.plan_out else out_dir / "adapter-plan.json"
    write_adapter_plan(plan, plan_path)
    result: dict[str, Any] = {"plan": str(plan_path), **plan}
    if args.execute:
        result = execute_adapter_plan(plan, cwd=args.cwd, timeout=args.timeout)
        result["plan"] = str(plan_path)

    want_preview = bool(
        getattr(args, "preview", False)
        or getattr(args, "preview_ansi", False)
        or getattr(args, "preview_html", None)
    )
    if want_preview:
        open_mode = (
            "always"
            if getattr(args, "preview_open", False)
            else ("never" if getattr(args, "preview_no_open", False) else "auto")
        )
        raw_out_path = Path(plan["output_path"])
        if args.cwd and not raw_out_path.is_absolute():
            preview_target = Path(args.cwd) / raw_out_path
        else:
            preview_target = raw_out_path
        if not preview_target.exists():
            preview_target = Path(args.spec)
        result["preview"] = _attach_cli_preview(
            preview_target,
            contract=args.contract,
            stats=getattr(args, "stats", None) or options.get("stats"),
            html_out=getattr(args, "preview_html", None),
            open_viewer=open_mode,
            ansi=bool(getattr(args, "preview_ansi", False)),
        )

    _json_print(result)
    return 0


def _print_template_list_human(items: list[dict[str, Any]]) -> None:
    if not items:
        print("No templates matched the requested filters.")
        return
    id_w = max(len("TEMPLATE ID"), max(len(str(it.get("id", ""))) for it in items))
    st_w = max(len("STATUS"), max(len(str(it.get("status", ""))) for it in items))
    cat_w = max(len("CATEGORY"), max(len(str(it.get("category", ""))) for it in items))
    header = f"{'TEMPLATE ID':<{id_w}}  {'STATUS':<{st_w}}  {'CATEGORY':<{cat_w}}  REQUIRED COLUMNS / INPUTS"
    print(header)
    print("-" * len(header))
    for it in items:
        req = it.get("required_columns") or it.get("required_input") or []
        req_str = ", ".join(req) if isinstance(req, list) else str(req)
        print(f"{str(it.get('id', '')):<{id_w}}  {str(it.get('status', '')):<{st_w}}  {str(it.get('category', '')):<{cat_w}}  {req_str}")


def _print_template_show_human(details: dict[str, Any]) -> None:
    print(f"Template: {details['id']}  ({details.get('category')} | {details.get('status')} | renderer={details.get('renderer_id')})")
    print(f"Description: {details.get('description', '')}")
    req = details.get("required_columns") or details.get("required_input") or []
    opt = details.get("optional_columns") or details.get("optional_input") or []
    print(f"Required columns/inputs: {req}")
    print(f"Optional columns/inputs: {opt}")
    aliases = details.get("column_aliases") or {}
    if aliases:
        print("\nColumn aliases (or map custom names with --col CANONICAL=YOUR_COL / --value ...):")
        for canon, alts in aliases.items():
            print(f"  {canon}: {', '.join(alts)}")
    opts = details.get("accepted_options") or {}
    if opts:
        print("\nAccepted render.yaml options / CLI flags:")
        for key, desc in opts.items():
            print(f"  {key}: {desc}")
    if details.get("cli_example"):
        print(f"\nExample:\n  {details['cli_example']}")


def _cmd_template(args: argparse.Namespace) -> int:
    if args.template_command == "list":
        items = list_templates(
            category=args.category,
            status=args.status,
        )
        if getattr(args, "human", False):
            _print_template_list_human(items)
        else:
            _json_print({"templates": items})
        return 0
    if args.template_command == "show":
        details = get_template_details(args.template_id)
        if getattr(args, "human", False):
            _print_template_show_human(details)
        else:
            _json_print(details)
        return 0

    columns_map = _extract_column_map(args)
    extra_opts = _extract_extra_options(args)
    result = init_template(
        args.template_id,
        args.figure_id,
        args.out_dir,
        purpose=args.purpose,
        claim=args.claim,
        results_question=args.results_question,
        data=args.data,
        stats=getattr(args, "stats", None),
        columns=columns_map or None,
        xlabel=getattr(args, "xlabel", None),
        ylabel=getattr(args, "ylabel", None),
        title=getattr(args, "title", None),
        error_bar=getattr(args, "error_bar", None),
        annotation_style=getattr(args, "annotation_style", None),
        formats=getattr(args, "formats", None),
        domain_profile=getattr(args, "domain_profile", None),
        palette=getattr(args, "palette", None),
        delimiter=_normalize_cli_delimiter(getattr(args, "delimiter", None)),
        width_in=getattr(args, "width_in", None),
        height_in=getattr(args, "height_in", None),
        dpi=getattr(args, "dpi", None),
        extra_options=extra_opts or None,
    )

    want_execute = bool(getattr(args, "execute", False))
    want_preview = bool(getattr(args, "preview", False) or getattr(args, "ansi", False))
    if want_execute or want_preview:
        spec = deepcopy(load_render_spec(result["render_spec"]))
        plan_dir = Path(".scifig") / "render-plans" / args.figure_id
        plan = plan_adapter(spec, plan_dir)
        plan_path = plan_dir / "adapter-plan.json"
        write_adapter_plan(plan, plan_path)
        exec_res = execute_adapter_plan(plan)
        exec_res["plan"] = str(plan_path)
        result["render_result"] = exec_res

    if want_preview:
        open_mode = (
            "always"
            if getattr(args, "preview_open", False)
            else ("never" if getattr(args, "preview_no_open", False) else "auto")
        )
        result["preview"] = _attach_cli_preview(
            Path(args.out_dir),
            contract=result["contract"],
            stats=getattr(args, "stats", None),
            open_viewer=open_mode,
            ansi=bool(getattr(args, "ansi", False)),
        )

    _json_print(result)
    return 0


def _cmd_preview(args: argparse.Namespace) -> int:
    open_mode = (
        "always"
        if getattr(args, "open_viewer", False)
        else ("never" if getattr(args, "no_open", False) else "auto")
    )
    payload = _attach_cli_preview(
        args.target,
        contract=args.contract,
        stats=args.stats,
        html_out=args.html,
        dpi=args.dpi,
        open_viewer=open_mode,
        ansi=args.ansi,
        ansi_width=args.ansi_width,
    )
    _json_print(payload)
    return 0


def _cmd_help(args: argparse.Namespace) -> int:
    parser = build_parser()
    current = parser
    for token in getattr(args, "topic", []) or []:
        sub_action = next(
            (action for action in current._actions if isinstance(action, argparse._SubParsersAction)),
            None,
        )
        if sub_action is None or token not in sub_action.choices:
            available = sorted(sub_action.choices) if sub_action is not None else []
            raise ValueError(
                f"unknown help topic {token!r}; available topics: {', '.join(available) or 'none'}"
            )
        current = sub_action.choices[token]
    current.print_help()
    return 0


def _cmd_asset_bioicon_register(args: argparse.Namespace) -> int:
    record = register_bioicon(
        args.manifest,
        icon_id=args.id,
        name=args.name,
        author=args.author,
        license_id=args.license,
        source=args.source,
        local_file=args.file,
        modified=args.modified,
        modification_note=args.modification_note,
        used_in=args.used_in or [],
        tags=args.tag or [],
    )
    _json_print({"manifest": str(args.manifest), "asset": record})
    return 0


def _cmd_asset_biocartoon_register(args: argparse.Namespace) -> int:
    record = register_biocartoon_asset(
        args.manifest,
        metadata_path=args.metadata,
        local_file=args.file,
        modified=args.modified,
        modification_note=args.modification_note,
        used_in=args.used_in or [],
    )
    _json_print({"manifest": str(args.manifest), "asset": record})
    return 0


def _cmd_asset_biocartoon_acquire(args: argparse.Namespace) -> int:
    result = acquire_biocartoon_asset(
        args.id,
        out_dir=args.out_dir,
        manifest_path=args.manifest,
        executable=args.exe,
        file_type=args.format,
        used_in=args.used_in or [],
        force=args.force,
    )
    _json_print(result)
    return 0


def _cmd_asset_bioicon_search(args: argparse.Namespace) -> int:
    payload = load_asset_manifest(args.manifest)
    _json_print({"matches": search_bioicons(payload, args.query)})
    return 0


def _cmd_asset_audit(args: argparse.Namespace) -> int:
    payload = load_asset_manifest(args.manifest)
    findings = audit_asset_manifest(payload)
    _json_print({"manifest": str(args.manifest), "findings": findings})
    return _exit_for_findings(findings)


def _attach_parser_docs_and_handler(
    parser: argparse.ArgumentParser,
    *,
    func: Any,
    formatter_class: type[argparse.HelpFormatter],
    description: str,
    epilog: str,
    subparser_docs: dict[str, tuple[str, str]],
) -> None:
    if not (parser.description or "").strip():
        parser.description = description
    if not (parser.epilog or "").strip():
        parser.epilog = epilog
    parser.formatter_class = formatter_class
    parser.set_defaults(func=func)
    for action in parser._actions:
        if not isinstance(action, argparse._SubParsersAction):
            continue
        for name, subparser in action.choices.items():
            sub_desc, sub_epilog = subparser_docs.get(name, (description, epilog))
            if not (subparser.description or "").strip():
                subparser.description = sub_desc
            if not (subparser.epilog or "").strip():
                subparser.epilog = sub_epilog
            subparser.formatter_class = formatter_class
            subparser.set_defaults(func=func)


def build_parser() -> argparse.ArgumentParser:
    fmt = argparse.RawDescriptionHelpFormatter
    parser = argparse.ArgumentParser(
        prog="scifig",
        description=(
            "Scientific figure contracts, biostatistics, template rendering, QC auditing, "
            "interactive previews, and SHA-256 reproducibility manifests."
        ),
        epilog=(
            "Quick human workflow:\n"
            "  scifig stats compare assay.tsv --method anova --posthoc dunnett --control WT --group arm --value foci --out stats.json\n"
            "  scifig template init column-scatter fig1 --out-dir figs/fig1 --data assay.tsv --stats stats.json --group arm --value foci --ylabel \"Foci / cell\" --execute --preview\n"
            "  scifig audit figs/fig1 --strict\n"
            "  scifig preview figs/fig1 --ansi --no-open\n"
            "  scifig help template init"
        ),
        formatter_class=fmt,
    )
    sub = parser.add_subparsers(dest="command", required=True)

    plan = sub.add_parser(
        "plan",
        help="create a Figure Contract skeleton",
        description="Initialize a standalone Figure Contract YAML file recording scientific claim, purpose, outputs, and QC level.",
        epilog=(
            "Examples:\n"
            "  scifig plan fig1 --purpose manuscript --claim \"Drug reduces viability\" --figure-type dose-response\n"
            "  scifig plan fig2 --purpose slides --claim \"Cohort progression timeline\" --results-question \"How long do responses last?\""
        ),
        formatter_class=fmt,
    )
    plan.add_argument("figure_id", help="short figure identifier (e.g. fig1)")
    plan.add_argument("--purpose", required=True, choices=["manuscript", "slides", "poster", "web", "report", "exploratory"], help="target communication medium")
    plan.add_argument("--claim", required=True, help="primary quantitative scientific claim supported by the figure")
    plan.add_argument("--results-question", help="concrete analytical question the figure answers")
    plan.add_argument("--figure-type", help="template or figure type (e.g. column-scatter, kaplan-meier, multipanel)")
    plan.add_argument("--outputs", nargs="+", default=["pdf", "svg", "png"], help="declared deliverable formats (default: pdf svg png)")
    plan.add_argument("--qc-level", default="draft", choices=["draft", "review", "final"], help="target QC strictness stage (default: draft)")
    plan.add_argument("--out", help="destination contract YAML path (default: .scifig/figures/<figure_id>/contract.yaml)")
    plan.set_defaults(func=_cmd_plan)

    validate = sub.add_parser(
        "validate",
        help="validate a Figure Contract",
        description="Validate a Figure Contract YAML/JSON file against the JSON Schema and emit advisory readiness warnings.",
        epilog=(
            "Examples:\n"
            "  scifig validate .scifig/figures/fig1/contract.yaml"
        ),
        formatter_class=fmt,
    )
    validate.add_argument("contract", help="path to contract.yaml or contract.json")
    validate.set_defaults(func=_cmd_validate)

    route = sub.add_parser(
        "route",
        help="resolve the registered renderer for a figure type or contract",
        description="Look up the deterministic renderer backend for a scientific figure type or Figure Contract without installing packages.",
        epilog=(
            "Examples:\n"
            "  scifig route superplot\n"
            "  scifig route raincloud\n"
            "  scifig route volcano --backend r\n"
            "  scifig route --contract .scifig/figures/fig1/contract.yaml --write-back"
        ),
        formatter_class=fmt,
    )
    route.add_argument("figure_type", nargs="?", help="figure type name (optional when --contract is supplied)")
    route.add_argument("--contract", help="path to contract.yaml to inspect")
    route.add_argument("--preferred", help="optional preferred renderer ID override")
    route.add_argument(
        "--backend",
        choices=["auto", "r", "python"],
        default=None,
        help="optional backend family preference (auto, r, or python; overrides .scifig/project.yaml preferred_backend)",
    )
    route.add_argument("--write-back", action="store_true", help="write selected renderer back into --contract")
    route.set_defaults(func=_cmd_route)

    palette = sub.add_parser(
        "palette",
        help="paper-level palette operations",
        description="Manage shared manuscript semantic color palettes, SHA-256 locks, contract bindings, and cross-figure consistency.",
        epilog=(
            "Examples:\n"
            "  scifig palette validate .scifig/paper-palette.yaml\n"
            "  scifig palette freeze .scifig/paper-palette.yaml\n"
            "  scifig palette bind .scifig/paper-palette.yaml .scifig/figures/fig1/contract.yaml"
        ),
        formatter_class=fmt,
    )
    palette_sub = palette.add_subparsers(dest="palette_command", required=True)
    palette_validate = palette_sub.add_parser(
        "validate",
        help="validate a paper palette YAML/JSON file",
        description="Check paper-palette.yaml against the paper palette schema and color format rules.",
        epilog="Examples:\n  scifig palette validate .scifig/paper-palette.yaml",
        formatter_class=fmt,
    )
    palette_validate.add_argument("palette", help="path to paper-palette.yaml")
    palette_validate.set_defaults(func=_cmd_palette_validate)

    palette_freeze = palette_sub.add_parser(
        "freeze",
        help="record a reproducible palette snapshot",
        description="Normalize hex colors, mark the palette frozen, and write a SHA-256 snapshot lock file.",
        epilog="Examples:\n  scifig palette freeze .scifig/paper-palette.yaml",
        formatter_class=fmt,
    )
    palette_freeze.add_argument("palette", help="path to paper-palette.yaml")
    palette_freeze.add_argument("--lock", help="optional custom path for the lock JSON file")
    palette_freeze.set_defaults(func=_cmd_palette_freeze)

    palette_thaw = palette_sub.add_parser(
        "thaw",
        help="return a snapshot palette to editable draft status",
        description="Re-open a frozen paper palette to draft status so semantic colors can evolve deliberately.",
        epilog="Examples:\n  scifig palette thaw .scifig/paper-palette.yaml",
        formatter_class=fmt,
    )
    palette_thaw.add_argument("palette", help="path to paper-palette.yaml")
    palette_thaw.set_defaults(func=_cmd_palette_thaw)

    palette_lock = palette_sub.add_parser(
        "check-lock",
        help="verify a palette against its SHA-256 lock file",
        description="Detect color or semantic drift between paper-palette.yaml and its frozen lock snapshot.",
        epilog="Examples:\n  scifig palette check-lock .scifig/paper-palette.yaml .scifig/paper-palette.yaml.lock.json --strict",
        formatter_class=fmt,
    )
    palette_lock.add_argument("palette", help="path to paper-palette.yaml")
    palette_lock.add_argument("lock", help="path to paper-palette.yaml.lock.json")
    palette_lock.add_argument("--strict", action="store_true", help="treat palette drift as an error")
    palette_lock.set_defaults(func=_cmd_palette_check_lock)

    palette_bind = palette_sub.add_parser(
        "bind",
        help="bind a paper palette snapshot to one or more contracts",
        description="Write paper_palette, paper_palette_id, and SHA-256 snapshot hash into one or more Figure Contracts.",
        epilog="Examples:\n  scifig palette bind .scifig/paper-palette.yaml figs/fig1/contract.yaml figs/fig2/contract.yaml",
        formatter_class=fmt,
    )
    palette_bind.add_argument("palette", help="path to paper-palette.yaml")
    palette_bind.add_argument("contracts", nargs="+", help="one or more Figure Contract YAML paths")
    palette_bind.add_argument("--reference", help="optional stored reference path for contract.style.paper_palette")
    palette_bind.set_defaults(func=_cmd_palette_bind)

    palette_cross = palette_sub.add_parser(
        "cross-check",
        help="check semantic palette consistency across figures",
        description="Compare semantic colors across Figure Contracts against the paper palette for unintended drift.",
        epilog="Examples:\n  scifig palette cross-check .scifig/paper-palette.yaml figs/*/contract.yaml --strict",
        formatter_class=fmt,
    )
    palette_cross.add_argument("palette", help="path to paper-palette.yaml")
    palette_cross.add_argument("contracts", nargs="+", help="one or more Figure Contract YAML paths")
    palette_cross.add_argument("--strict", action="store_true", help="treat semantic drift as an error")
    palette_cross.set_defaults(func=_cmd_palette_cross)

    audit = sub.add_parser(
        "audit",
        help="audit rendered outputs and optional geometry/palette/stats",
        description=(
            "Inspect rendered PDF, SVG, and raster outputs (or a figure directory directly) for DPI, font embedding, "
            "text collisions, contrast, journal compliance, panel alignment, accessibility, editorial hygiene, "
            "cross-format parity, and statistical integrity."
        ),
        epilog=(
            "Examples:\n"
            "  scifig audit figs/fig1 --strict\n"
            "  scifig audit figs/fig1/output.svg figs/fig1/output.pdf figs/fig1/output.png --editorial --check-parity --strict\n"
            "  scifig audit figs/fig1/output.pdf figs/fig1/output.png --contract figs/fig1/contract.yaml --stats stats.json --min-dpi 300 --strict"
        ),
        formatter_class=fmt,
    )
    audit.add_argument("outputs", nargs="*", help="output files (PDF/SVG/PNG/TIFF) or a figure directory containing output.* + contract.yaml")
    audit.add_argument("--geometry", help="optional geometry.json for physical panel alignment checks")
    audit.add_argument("--palette", help="optional paper-palette.yaml for contrast and Delta-E screening")
    audit.add_argument("--contract", help="optional Figure Contract YAML (auto-detected when auditing a directory)")
    audit.add_argument("--stats", help="optional validated stats.json file for statistical integrity audit")
    audit.add_argument("--project-root", help="project root for resolving contract-relative stats_file paths")
    audit.add_argument("--report", help="write audit JSON report to this path")
    audit.add_argument("--qa-dir", help="directory for PDF collision overlay markers")
    audit.add_argument("--min-dpi", type=float, default=None, help="minimum required physical DPI for raster outputs")
    audit.add_argument("--journal-profile", help="optional verified journal profile JSON to validate rendered outputs against")
    audit.add_argument("--editorial", action="store_true", help="enable opt-in editorial figure checks (panel-letter titles, decorative divider lines, uniform card mosaics)")
    audit.add_argument("--check-parity", action="store_true", help="run cross-format SVG/PDF/PNG geometry, text-recall, and pixel parity checks")
    audit.add_argument("--strict", action="store_true", help="treat warnings and errors as blocking failures (exit code 2)")
    audit.add_argument("--alignment-tolerance-pt", type=float, default=1.5, help="maximum edge alignment drift in pt (default: 1.5)")
    audit.add_argument("--background", default="#FFFFFF", help="background hex color for contrast checks (default: #FFFFFF)")
    audit.add_argument("--min-contrast", type=float, default=3.0, help="minimum WCAG contrast ratio (default: 3.0)")
    audit.add_argument("--min-delta-e", type=float, default=12.0, help="minimum CIELAB Delta-E separation (default: 12.0)")
    audit.set_defaults(func=_cmd_audit)

    export_svg = sub.add_parser(
        "export-svg",
        help="convert an SVG master to an embedded-font PDF and optional high-DPI PNG",
        description="Convert a physical-millimeter SVG master to an embedded TrueType Arial/Liberation Sans PDF and optional high-DPI PNG.",
        epilog=(
            "Examples:\n"
            "  scifig export-svg figs/fig1.svg --pdf figs/fig1.pdf --png figs/fig1.png --dpi 300"
        ),
        formatter_class=fmt,
    )
    export_svg.add_argument("svg", help="source SVG file path")
    export_svg.add_argument("--pdf", required=True, help="output PDF file path")
    export_svg.add_argument("--png", help="optional output PNG file path")
    export_svg.add_argument("--dpi", type=int, default=600, help="PNG render and physical pHYs DPI (default: 600)")
    export_svg.add_argument("--units-per-mm", type=float, default=10.0, help="SVG user units per millimeter (default: 10.0)")
    export_svg.set_defaults(func=_cmd_export_svg)

    render = sub.add_parser(
        "render",
        help="plan or explicitly execute a renderer spec with optional CLI overrides",
        description=(
            "Generate an inspectable adapter execution plan from render.yaml (and optional contract.yaml), or pass "
            "--execute to run it. Supports overriding columns, stats.json, axis labels, formats, and generating a preview."
        ),
        epilog=(
            "Examples:\n"
            "  scifig render figs/fig1/render.yaml\n"
            "  scifig render figs/fig1/render.yaml --contract figs/fig1/contract.yaml --execute --preview\n"
            "  scifig render figs/fig1/render.yaml --stats stats.json --col value=foci_count --ylabel \"Foci / cell\" --formats pdf png --write-back --execute"
        ),
        formatter_class=fmt,
    )
    render.add_argument("spec", help="YAML/JSON render spec (render.yaml)")
    render.add_argument("--contract", help="optional Figure Contract YAML (auto-resolves palette, domain_profile, and stats)")
    render.add_argument("--out-dir", help="plan/staging directory (default: .scifig/render-plans/<spec-stem>)")
    render.add_argument("--plan-out", help="custom path for adapter-plan.json")
    render.add_argument("--execute", action="store_true", help="execute the generated command; never installs dependencies")
    render.add_argument("--allow-renderer-override", action="store_true", help="allow rendering with a different renderer than declared in --contract")
    render.add_argument("--cwd", help="working directory for adapter execution")
    render.add_argument("--timeout", type=int, help="execution timeout in seconds")
    _add_template_render_options(render, include_render_flags=True)
    render.set_defaults(func=_cmd_render)

    preview = sub.add_parser(
        "preview",
        help="generate an offline HTML5 QC inspector, raster preview, and optional terminal ANSI preview",
        description=(
            "Inspect a rendered figure (.pdf, .png, .svg), render.yaml, or figure directory. Generates a raster preview PNG, "
            "a self-contained HTML5 viewer with zoom/column-width toggles, PDF collision overlays when needed, and optional 24-bit terminal ANSI art."
        ),
        epilog=(
            "Examples:\n"
            "  scifig preview figs/fig1\n"
            "  scifig preview figs/fig1/output.pdf --stats stats.json --ansi --no-open\n"
            "  scifig preview figs/fig1/render.yaml --html review/fig1-inspector.html --dpi 300"
        ),
        formatter_class=fmt,
    )
    preview.add_argument("target", help="rendered figure file (.pdf/.png/.svg), render.yaml, or figure directory")
    preview.add_argument("--contract", help="optional Figure Contract YAML path (auto-detected in target directory)")
    preview.add_argument("--stats", help="optional validated stats.json path (auto-detected from contract or directory)")
    preview.add_argument("--html", help="output path for the offline HTML5 inspector (default: <figure_dir>/preview.html)")
    preview.add_argument("--dpi", type=int, default=220, help="rasterization DPI when building PNG from PDF/SVG (default: 220)")
    preview_open_group = preview.add_mutually_exclusive_group()
    preview_open_group.add_argument("--open", dest="open_viewer", action="store_true", help="open preview.html in system browser/viewer when available")
    preview_open_group.add_argument("--no-open", dest="no_open", action="store_true", help="do not launch desktop viewer (headless-safe)")
    preview.add_argument("--ansi", action="store_true", help="print a 24-bit ANSI truecolor half-block thumbnail to stderr")
    preview.add_argument("--ansi-width", type=int, default=72, help="character width for ANSI terminal preview (default: 72)")
    preview.set_defaults(func=_cmd_preview)

    help_cmd = sub.add_parser(
        "help",
        help="show detailed help and examples for any scifig command or subcommand",
        description="Display detailed command usage, arguments, and examples for scifig or any nested subcommand.",
        epilog=(
            "Examples:\n"
            "  scifig help\n"
            "  scifig help template init\n"
            "  scifig help stats compare\n"
            "  scifig help r doctor\n"
            "  scifig help compose build"
        ),
        formatter_class=fmt,
    )
    help_cmd.add_argument("topic", nargs="*", help="optional command and subcommand path (e.g. template init)")
    help_cmd.set_defaults(func=_cmd_help)

    assets = sub.add_parser(
        "assets",
        help="traceable third-party asset operations",
        description="Search, acquire, register SHA-256 provenance, and audit licenses for third-party Bioicons and BioCartoon assets.",
        epilog=(
            "Examples:\n"
            "  scifig assets biocartoon-acquire BA001505 --used-in fig1\n"
            "  scifig assets bioicon-search mitochondria\n"
            "  scifig assets audit --manifest .scifig/assets/bioicons.json"
        ),
        formatter_class=fmt,
    )
    assets_sub = assets.add_subparsers(dest="assets_command", required=True)
    bio_register = assets_sub.add_parser("bioicon-register", help="register one Bioicons asset with per-icon license metadata", description="Record author, license, source URL, modifications, and SHA-256 for a local Bioicons file.", epilog="Examples:\n  scifig assets bioicon-register --id tube --name \"Blood tube\" --author \"Marcel Tisch\" --license CC0-1.0 --source https://bioicons.com --file tube.svg --used-in fig1", formatter_class=fmt)
    bio_register.add_argument("--manifest", default=".scifig/assets/bioicons.json", help="asset manifest JSON path")
    bio_register.add_argument("--id", required=True, help="unique icon identifier")
    bio_register.add_argument("--name", required=True, help="human-readable icon name")
    bio_register.add_argument("--author", required=True, help="icon creator/author name")
    bio_register.add_argument("--license", required=True, help="per-icon license identifier (e.g. CC0-1.0, CC-BY-4.0)")
    bio_register.add_argument("--source", required=True, help="canonical upstream source URL")
    bio_register.add_argument("--file", help="local SVG/PNG file path to checksum")
    bio_register.add_argument("--modified", action="store_true", help="mark that the local icon was modified (e.g. recolored)")
    bio_register.add_argument("--modification-note", help="description of local modifications")
    bio_register.add_argument("--used-in", action="append", default=[], help="figure ID(s) using this icon (repeatable)")
    bio_register.add_argument("--tag", action="append", default=[], help="searchable keyword tag (repeatable)")
    bio_register.set_defaults(func=_cmd_asset_bioicon_register)

    bio_search = assets_sub.add_parser("bioicon-search", help="search the local Bioicons provenance index", description="Search registered icons in a local Bioicons provenance manifest.", epilog="Examples:\n  scifig assets bioicon-search crispr", formatter_class=fmt)
    bio_search.add_argument("query", help="substring or tag query")
    bio_search.add_argument("--manifest", default=".scifig/assets/bioicons.json", help="manifest JSON path")
    bio_search.set_defaults(func=_cmd_asset_bioicon_search)

    bc_register = assets_sub.add_parser("biocartoon-register", help="register a BioCartoon icon from saved 'biocartoon get ID --json' metadata", description="Register a previously fetched BioCartoon SVG/PNG asset alongside its metadata JSON.", epilog="Examples:\n  scifig assets biocartoon-register --metadata asset.json --file assets/mito.svg --used-in fig1", formatter_class=fmt)
    bc_register.add_argument("--manifest", default=".scifig/assets/biocartoon.json", help="BioCartoon manifest JSON path")
    bc_register.add_argument("--metadata", required=True, help="saved metadata JSON from 'biocartoon get <ID> --json'")
    bc_register.add_argument("--file", required=True, help="downloaded local SVG or PNG path")
    bc_register.add_argument("--modified", action="store_true", help="mark that the asset was locally edited")
    bc_register.add_argument("--modification-note", help="note describing edits")
    bc_register.add_argument("--used-in", action="append", default=[], help="figure ID(s) using this asset (repeatable)")
    bc_register.set_defaults(func=_cmd_asset_biocartoon_register)

    bc_acquire = assets_sub.add_parser(
        "biocartoon-acquire",
        help="download ONE selected icon using the real BioCartoon CLI and register its metadata",
        description="Fetch a selected BioCartoon catalog entry via the upstream biocartoon CLI and register its license and SHA-256.",
        epilog="Examples:\n  scifig assets biocartoon-acquire BA001505 --used-in fig2",
        formatter_class=fmt,
    )
    bc_acquire.add_argument("id", help="catalog ID selected after visual/license review")
    bc_acquire.add_argument("--out-dir", default="assets/biocartoon", help="destination directory for downloaded icon")
    bc_acquire.add_argument("--manifest", default=".scifig/assets/biocartoon.json", help="BioCartoon manifest JSON path")
    bc_acquire.add_argument("--exe", help="path to upstream biocartoon executable")
    bc_acquire.add_argument("--format", choices=("auto", "svg", "png"), default="auto", help="preferred download format (default: auto)")
    bc_acquire.add_argument("--used-in", action="append", default=[], help="figure ID(s) using this asset (repeatable)")
    bc_acquire.add_argument("--force", action="store_true", help="explicitly replace an existing downloaded asset")
    bc_acquire.set_defaults(func=_cmd_asset_biocartoon_acquire)

    bc_search = assets_sub.add_parser("biocartoon-search", help="search locally registered BioCartoon icon metadata", description="Search locally registered BioCartoon entries.", epilog="Examples:\n  scifig assets biocartoon-search nucleus", formatter_class=fmt)
    bc_search.add_argument("query", help="search query string")
    bc_search.add_argument("--manifest", default=".scifig/assets/biocartoon.json", help="BioCartoon manifest JSON path")
    bc_search.set_defaults(func=_cmd_asset_bioicon_search)

    asset_audit = assets_sub.add_parser("audit", help="audit asset provenance/license metadata", description="Verify licenses, required credits, and SHA-256 checksums across a registered asset manifest.", epilog="Examples:\n  scifig assets audit --manifest .scifig/assets/bioicons.json", formatter_class=fmt)
    asset_audit.add_argument("--manifest", default=".scifig/assets/bioicons.json", help="asset manifest JSON path")
    asset_audit.set_defaults(func=_cmd_asset_audit)

    manifest = sub.add_parser(
        "manifest",
        help="write a reproducibility manifest",
        description="Record SHA-256 hashes of the Figure Contract, inputs, stats.json, code, rendered outputs, and software versions.",
        epilog=(
            "Examples:\n"
            "  scifig manifest figs/fig1/contract.yaml --renderer matplotlib --stats stats.json --input assay.tsv --output figs/fig1/output.pdf --write figs/fig1/manifest.json\n"
            "  scifig manifest figs/fig2/contract.yaml --renderer ggplot2-r --include-r --output figs/fig2/output.svg --write figs/fig2/manifest.json"
        ),
        formatter_class=fmt,
    )
    manifest.add_argument("contract", help="path to contract.yaml")
    manifest.add_argument("--renderer", required=True, help="renderer identifier (e.g. matplotlib, fignimble, ggplot2-r)")
    manifest.add_argument("--renderer-version", help="explicit renderer version string")
    manifest.add_argument("--palette", help="path to paper-palette.yaml")
    manifest.add_argument("--input", action="append", default=[], help="input data file path (repeatable)")
    manifest.add_argument("--code", action="append", default=[], help="plotting/analysis script path (repeatable)")
    manifest.add_argument("--output", action="append", default=[], help="rendered output file path (repeatable)")
    manifest.add_argument("--stats", action="append", default=[], help="validated stats.json file(s) to hash and record (repeatable)")
    manifest.add_argument("--package", action="append", default=[], help="extra package name to capture version for (repeatable)")
    manifest.add_argument("--include-r", action="store_true", help="capture R runtime and package versions into manifest.environment.r_environment")
    manifest.add_argument("--command", help="command line that produced the figure")
    manifest.add_argument("--fignimble-report", help="Fignimble info JSON, render plan JSON, or plan directory")
    manifest.add_argument("--biocartoon-manifest", help="BioCartoon asset manifest path (default: .scifig/assets/biocartoon.json)")
    manifest.add_argument("--project-root", default=".", help="project root for resolving relative paths (default: .)")
    manifest.add_argument("--write", help="output manifest.json path (default: .scifig/figures/<figure_id>/manifest.json)")
    manifest.set_defaults(func=_cmd_manifest)

    repro = sub.add_parser(
        "repro-check",
        help="verify a reproducibility manifest",
        description="Recompute SHA-256 digests recorded in manifest.json and fail with exit code 2 if any file or snapshot drifted.",
        epilog="Examples:\n  scifig repro-check figs/fig1/manifest.json",
        formatter_class=fmt,
    )
    repro.add_argument("manifest", help="path to manifest.json")
    repro.add_argument("--project-root", default=".", help="project root for resolving paths (default: .)")
    repro.set_defaults(func=_cmd_repro_check)

    package = sub.add_parser(
        "package",
        help="package contract, manifest, outputs, and checksums",
        description="Bundle a non-drifted Figure Contract, manifest.json, palette, outputs, and checksums into a portable folder.",
        epilog="Examples:\n  scifig package figs/fig1/contract.yaml figs/fig1/manifest.json --out packages/fig1",
        formatter_class=fmt,
    )
    package.add_argument("contract", help="path to contract.yaml")
    package.add_argument("manifest", help="path to verified manifest.json")
    package.add_argument("--out", required=True, help="output bundle directory")
    package.add_argument("--project-root", default=".", help="project root for resolving paths (default: .)")
    package.set_defaults(func=_cmd_package)

    template = sub.add_parser(
        "template",
        help="reusable scientific figure templates",
        description="Discover built-in figure templates, inspect column/option schemas, and initialize ready-to-run figures directly from CLI flags.",
        epilog=(
            "Examples:\n"
            "  scifig template list --status ready --human\n"
            "  scifig template show superplot --human\n"
            "  scifig template init superplot fig1 --out-dir figs/fig1 --data assay.csv --stats stats.json --group arm --value foci --replicate donor --execute --preview"
        ),
        formatter_class=fmt,
    )
    template_sub = template.add_subparsers(dest="template_command", required=True)
    template_list = template_sub.add_parser(
        "list",
        help="list available templates",
        description="List built-in scientific figure templates filtered optionally by domain category or readiness status.",
        epilog="Examples:\n  scifig template list --category experimental --human\n  scifig template list --status ready",
        formatter_class=fmt,
    )
    template_list.add_argument("--category", help="filter by template category (e.g. experimental, clinical, genomics, oncology)")
    template_list.add_argument("--status", choices=["ready", "adapter-ready", "scaffold-only"], help="filter by implementation readiness")
    template_list.add_argument("--human", "--table", dest="human", action="store_true", help="print an aligned human-readable summary table instead of JSON")
    template_list.set_defaults(func=_cmd_template)

    template_show = template_sub.add_parser(
        "show",
        help="show one template contract, accepted options, and column aliases",
        description="Display required/optional columns, accepted column aliases, supported render.yaml/CLI options, and a ready-to-run command example.",
        epilog="Examples:\n  scifig template show column-scatter --human\n  scifig template show kaplan-meier",
        formatter_class=fmt,
    )
    template_show.add_argument("template_id", help="template identifier (see 'scifig template list')")
    template_show.add_argument("--human", "--table", dest="human", action="store_true", help="print a human-readable cheat sheet instead of JSON")
    template_show.set_defaults(func=_cmd_template)

    template_init = template_sub.add_parser(
        "init",
        help="create contract + render spec scaffold (and optionally execute & preview in one command)",
        description=(
            "Initialize contract.yaml and render.yaml for a figure template. Supports direct column mapping (--col / --group / --value ...), "
            "binding stats.json (--stats), setting axis labels (--xlabel / --ylabel / --title), choosing output formats, and optional --execute / --preview."
        ),
        epilog=(
            "Examples:\n"
            "  scifig template init column-scatter fig1 --out-dir figs/fig1 --data assay.tsv --stats stats.json --col value=foci_count --ylabel \"Foci / cell\" --execute --preview\n"
            "  scifig template init dose-response fig2 --out-dir figs/fig2 --data ic50.csv --stats dr_stats.json --dose conc_nM --response viability_pct --group line --execute\n"
            "  scifig template init kaplan-meier fig3 --out-dir figs/fig3 --data surv.tsv --stats km_stats.json --duration months --event progressed --group arm --execute"
        ),
        formatter_class=fmt,
    )
    template_init.add_argument("template_id", help="template identifier (see 'scifig template list')")
    template_init.add_argument("figure_id", help="short figure ID (e.g. fig1)")
    template_init.add_argument("--out-dir", required=True, help="directory for contract.yaml, render.yaml, and outputs")
    template_init.add_argument(
        "--purpose",
        default="manuscript",
        choices=["manuscript", "slides", "poster", "web", "report", "exploratory"],
        help="target medium (default: manuscript)",
    )
    template_init.add_argument("--claim", default="REPLACE_WITH_MAIN_SCIENTIFIC_CLAIM", help="primary scientific claim for the figure")
    template_init.add_argument("--results-question", help="concrete analytical question the figure answers")
    template_init.add_argument("--data", help="input TSV or CSV table path (comma delimiter auto-detected for .csv)")
    _add_template_render_options(template_init, include_init_flags=True)
    template_init.set_defaults(func=_cmd_template)

    register_orchestration_subparsers(sub)
    register_stats_subparsers(sub)

    r_parser = register_r_subparser(sub)
    _attach_parser_docs_and_handler(
        r_parser,
        func=dispatch_r,
        formatter_class=fmt,
        description=(
            "Inspect the external R runtime, browse the curated CRAN/Bioconductor catalog across "
            "9 scientific domains, materialize scifig_theme.R, and emit read-only install plans."
        ),
        epilog=(
            "Examples:\n"
            "  scifig r doctor --human\n"
            "  scifig r catalog --domain oncology --human\n"
            "  scifig r install-plan --tiers core clinical_oncology"
        ),
        subparser_docs={
            "doctor": (
                "Inspect Rscript, renv activation, Cairo/SVG capabilities, Arial/Liberation Sans fonts, and installed packages.",
                "Examples:\n  scifig r doctor --human\n  scifig r doctor --tiers core clinical_oncology --strict",
            ),
            "catalog": (
                "Browse curated CRAN and Bioconductor R scientific visualization libraries by tier, domain, figure type, or license.",
                "Examples:\n  scifig r catalog --domain oncology --human\n  scifig r catalog --tier core",
            ),
            "install-plan": (
                "Emit a read-only R installation script (CRAN/Bioconductor or renv::install) without ever executing installations automatically.",
                "Examples:\n  scifig r install-plan --tiers core clinical_oncology\n  scifig r install-plan --domains genomics --renv --out install_r.R",
            ),
            "init-theme": (
                "Copy packaged r/scifig_theme.R to a standalone project file for direct sourcing in R scripts.",
                "Examples:\n  scifig r init-theme --out scripts/scifig_theme.R",
            ),
            "env-snapshot": (
                "Capture a deterministic SHA-256-hashed R environment snapshot (version, libPaths, renv, packages) for manifests.",
                "Examples:\n  scifig r env-snapshot --packages ggplot2 svglite --out .scifig/r-env.json",
            ),
        },
    )

    compose_parser = register_compose_subparser(sub)
    _attach_parser_docs_and_handler(
        compose_parser,
        func=dispatch_compose,
        formatter_class=fmt,
        description=(
            "Build pure-vector multi-backend SVG figure plates combining R svglite, nf-metro, Matplotlib, "
            "and 2D orthographic vector icons at exact physical millimeter coordinates."
        ),
        epilog=(
            "Examples:\n"
            "  scifig compose build compose.yaml --out-dir results/fig1 --editorial-qc --check-parity --strict-qc\n"
            "  scifig compose inspect-anchors panels/metro.svg --backend nf-metro"
        ),
        subparser_docs={
            "build": (
                "Compose heterogeneous SVG panels declared in compose.yaml into a publication plate (SVG/PDF/PNG), standalone modules, and geometry.json.",
                "Examples:\n  scifig compose build compose.yaml --out-dir results/fig1\n  scifig compose build compose.yaml --out-dir results/fig1 --strict-qc --editorial-qc --check-parity",
            ),
            "inspect-anchors": (
                "Inspect an SVG panel's detected backend, viewBox, physical pt dimensions, and station/slot anchor coordinates.",
                "Examples:\n  scifig compose inspect-anchors panels/pipeline.svg --backend nf-metro\n  scifig compose inspect-anchors panels/cohort.svg --anchors panels/cohort_anchors.json",
            ),
        },
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except (
        FileNotFoundError,
        ImportError,
        KeyError,
        ValueError,
        TypeError,
        RuntimeError,
        ContractValidationError,
        RenderSpecValidationError,
        yaml.YAMLError,
        csv.Error,
        OSError,
        ET.ParseError,
    ) as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
