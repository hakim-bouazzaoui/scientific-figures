"""Command-line interface for contracts, routing, QC, and reproducibility."""

from __future__ import annotations

import argparse
from copy import deepcopy
import json
import sys
from pathlib import Path
from typing import Any, Sequence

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
from .qc import (
    audit_accessibility_contract,
    audit_against_journal_profile,
    audit_color_set,
    audit_outputs,
    audit_statistics_contract,
    findings_summary,
    write_audit_report,
)
from .registry import route_renderer
from .render_spec import RenderSpecValidationError, load_render_spec
from .stats_cli import register_stats_subparsers
from .templates import get_template, init_template, list_templates


def _json_print(payload: Any) -> None:
    print(json.dumps(payload, indent=2, ensure_ascii=False))


def _exit_for_findings(
    findings: list[dict[str, Any]],
    *,
    strict: bool = False,
) -> int:
    severities = {"error", "warning"} if strict else {"error"}
    return 2 if any(item.get("severity") in severities for item in findings) else 0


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
    except (ContractValidationError, ValueError, TypeError) as exc:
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
    result = route_renderer(figure_type, preferred=preferred)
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


def _cmd_audit(args: argparse.Namespace) -> int:
    report = audit_outputs(
        args.outputs,
        qa_dir=args.qa_dir,
        min_dpi=args.min_dpi,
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


def _cmd_render(args: argparse.Namespace) -> int:
    spec = deepcopy(load_render_spec(args.spec))
    if args.contract:
        contract = load_contract(args.contract)
        selected = (contract.get("renderer") or {}).get("selected")
        if selected and selected != spec["renderer_id"] and not args.allow_renderer_override:
            raise ValueError(
                f"render spec renderer {spec['renderer_id']!r} differs from contract-selected renderer {selected!r}; "
                "use --allow-renderer-override only for a deliberate exception"
            )
        options = spec.setdefault("options", {})
        if not options.get("palette_path"):
            bound_palette = _resolve_contract_palette(contract, args.contract, cwd=args.cwd)
            if bound_palette is not None:
                options["palette_path"] = str(bound_palette)
        if "domain_profile" not in options:
            contract_style = contract.get("style") or {}
            if isinstance(contract_style, dict) and contract_style.get("domain_profile"):
                options["domain_profile"] = str(contract_style["domain_profile"])
    out_dir = Path(args.out_dir) if args.out_dir else Path(".scifig") / "render-plans" / Path(args.spec).stem
    plan = plan_adapter(spec, out_dir)
    plan_path = Path(args.plan_out) if args.plan_out else out_dir / "adapter-plan.json"
    write_adapter_plan(plan, plan_path)
    result: dict[str, Any] = {"plan": str(plan_path), **plan}
    if args.execute:
        result = execute_adapter_plan(plan, cwd=args.cwd, timeout=args.timeout)
        result["plan"] = str(plan_path)
    _json_print(result)
    return 0


def _cmd_template(args: argparse.Namespace) -> int:
    if args.template_command == "list":
        _json_print(
            {
                "templates": list_templates(
                    category=args.category,
                    status=args.status,
                )
            }
        )
        return 0
    if args.template_command == "show":
        _json_print(get_template(args.template_id))
        return 0
    result = init_template(
        args.template_id,
        args.figure_id,
        args.out_dir,
        purpose=args.purpose,
        claim=args.claim,
        results_question=args.results_question,
        data=args.data,
    )
    _json_print(result)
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


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="scifig", description="Scientific figure contracts, routing, QC, and reproducibility")
    sub = parser.add_subparsers(dest="command", required=True)

    plan = sub.add_parser("plan", help="create a Figure Contract skeleton")
    plan.add_argument("figure_id")
    plan.add_argument("--purpose", required=True, choices=["manuscript", "slides", "poster", "web", "report", "exploratory"])
    plan.add_argument("--claim", required=True)
    plan.add_argument("--results-question")
    plan.add_argument("--figure-type")
    plan.add_argument("--outputs", nargs="+", default=["pdf", "svg", "png"])
    plan.add_argument("--qc-level", default="draft", choices=["draft", "review", "final"])
    plan.add_argument("--out")
    plan.set_defaults(func=_cmd_plan)

    validate = sub.add_parser("validate", help="validate a Figure Contract")
    validate.add_argument("contract")
    validate.set_defaults(func=_cmd_validate)

    route = sub.add_parser("route", help="resolve the registered renderer for a figure type or contract")
    route.add_argument("figure_type", nargs="?")
    route.add_argument("--contract")
    route.add_argument("--preferred")
    route.add_argument("--write-back", action="store_true")
    route.set_defaults(func=_cmd_route)

    palette = sub.add_parser("palette", help="paper-level palette operations")
    palette_sub = palette.add_subparsers(dest="palette_command", required=True)
    palette_validate = palette_sub.add_parser("validate")
    palette_validate.add_argument("palette")
    palette_validate.set_defaults(func=_cmd_palette_validate)
    palette_freeze = palette_sub.add_parser("freeze", help="record a reproducible palette snapshot")
    palette_freeze.add_argument("palette")
    palette_freeze.add_argument("--lock")
    palette_freeze.set_defaults(func=_cmd_palette_freeze)
    palette_thaw = palette_sub.add_parser("thaw", help="return a snapshot palette to editable draft status")
    palette_thaw.add_argument("palette")
    palette_thaw.set_defaults(func=_cmd_palette_thaw)
    palette_lock = palette_sub.add_parser("check-lock")
    palette_lock.add_argument("palette")
    palette_lock.add_argument("lock")
    palette_lock.add_argument("--strict", action="store_true", help="treat palette drift as an error")
    palette_lock.set_defaults(func=_cmd_palette_check_lock)
    palette_bind = palette_sub.add_parser("bind")
    palette_bind.add_argument("palette")
    palette_bind.add_argument("contracts", nargs="+")
    palette_bind.add_argument("--reference")
    palette_bind.set_defaults(func=_cmd_palette_bind)
    palette_cross = palette_sub.add_parser("cross-check")
    palette_cross.add_argument("palette")
    palette_cross.add_argument("contracts", nargs="+")
    palette_cross.add_argument("--strict", action="store_true", help="treat semantic drift as an error")
    palette_cross.set_defaults(func=_cmd_palette_cross)

    audit = sub.add_parser("audit", help="audit rendered outputs and optional geometry/palette")
    audit.add_argument("outputs", nargs="*")
    audit.add_argument("--geometry")
    audit.add_argument("--palette")
    audit.add_argument("--contract")
    audit.add_argument("--stats", help="optional validated stats.json file for statistical integrity audit")
    audit.add_argument("--project-root", help="project root for resolving contract-relative stats_file paths")
    audit.add_argument("--report")
    audit.add_argument("--qa-dir")
    audit.add_argument("--min-dpi", type=float, default=None, help="minimum required physical DPI for raster outputs")
    audit.add_argument("--journal-profile", help="optional journal profile JSON to validate rendered outputs against")
    audit.add_argument("--strict", action="store_true", help="treat warnings and errors as blocking failures (exit code 2)")
    audit.add_argument("--alignment-tolerance-pt", type=float, default=1.5)
    audit.add_argument("--background", default="#FFFFFF")
    audit.add_argument("--min-contrast", type=float, default=3.0)
    audit.add_argument("--min-delta-e", type=float, default=12.0)
    audit.set_defaults(func=_cmd_audit)

    export_svg = sub.add_parser(
        "export-svg",
        help="convert an SVG master to an embedded-font PDF and optional high-DPI PNG",
    )
    export_svg.add_argument("svg", help="source SVG file path")
    export_svg.add_argument("--pdf", required=True, help="output PDF file path")
    export_svg.add_argument("--png", help="optional output PNG file path")
    export_svg.add_argument("--dpi", type=int, default=600, help="PNG render and physical pHYs DPI")
    export_svg.add_argument("--units-per-mm", type=float, default=10.0, help="SVG user units per millimeter")
    export_svg.set_defaults(func=_cmd_export_svg)

    render = sub.add_parser("render", help="plan or explicitly execute a specialized renderer adapter")
    render.add_argument("spec", help="YAML/JSON render spec")
    render.add_argument("--contract")
    render.add_argument("--out-dir")
    render.add_argument("--plan-out")
    render.add_argument("--execute", action="store_true", help="execute the generated command; never installs dependencies")
    render.add_argument("--allow-renderer-override", action="store_true")
    render.add_argument("--cwd")
    render.add_argument("--timeout", type=int)
    render.set_defaults(func=_cmd_render)

    assets = sub.add_parser("assets", help="traceable third-party asset operations")
    assets_sub = assets.add_subparsers(dest="assets_command", required=True)
    bio_register = assets_sub.add_parser("bioicon-register", help="register one Bioicons asset with per-icon license metadata")
    bio_register.add_argument("--manifest", default=".scifig/assets/bioicons.json")
    bio_register.add_argument("--id", required=True)
    bio_register.add_argument("--name", required=True)
    bio_register.add_argument("--author", required=True)
    bio_register.add_argument("--license", required=True)
    bio_register.add_argument("--source", required=True)
    bio_register.add_argument("--file")
    bio_register.add_argument("--modified", action="store_true")
    bio_register.add_argument("--modification-note")
    bio_register.add_argument("--used-in", action="append", default=[])
    bio_register.add_argument("--tag", action="append", default=[])
    bio_register.set_defaults(func=_cmd_asset_bioicon_register)
    bio_search = assets_sub.add_parser("bioicon-search", help="search the local Bioicons provenance index")
    bio_search.add_argument("query")
    bio_search.add_argument("--manifest", default=".scifig/assets/bioicons.json")
    bio_search.set_defaults(func=_cmd_asset_bioicon_search)
    bc_register = assets_sub.add_parser("biocartoon-register", help="register a BioCartoon icon from saved 'biocartoon get ID --json' metadata")
    bc_register.add_argument("--manifest", default=".scifig/assets/biocartoon.json")
    bc_register.add_argument("--metadata", required=True)
    bc_register.add_argument("--file", required=True)
    bc_register.add_argument("--modified", action="store_true")
    bc_register.add_argument("--modification-note")
    bc_register.add_argument("--used-in", action="append", default=[])
    bc_register.set_defaults(func=_cmd_asset_biocartoon_register)
    bc_acquire = assets_sub.add_parser(
        "biocartoon-acquire",
        help="download ONE selected icon using the real BioCartoon CLI and register its metadata",
    )
    bc_acquire.add_argument("id", help="catalog ID selected after visual/license review")
    bc_acquire.add_argument("--out-dir", default="assets/biocartoon")
    bc_acquire.add_argument("--manifest", default=".scifig/assets/biocartoon.json")
    bc_acquire.add_argument("--exe", help="path to upstream biocartoon executable")
    bc_acquire.add_argument("--format", choices=("auto", "svg", "png"), default="auto")
    bc_acquire.add_argument("--used-in", action="append", default=[])
    bc_acquire.add_argument("--force", action="store_true", help="explicitly replace a downloaded asset")
    bc_acquire.set_defaults(func=_cmd_asset_biocartoon_acquire)
    bc_search = assets_sub.add_parser("biocartoon-search", help="search locally registered BioCartoon icon metadata")
    bc_search.add_argument("query")
    bc_search.add_argument("--manifest", default=".scifig/assets/biocartoon.json")
    bc_search.set_defaults(func=_cmd_asset_bioicon_search)
    asset_audit = assets_sub.add_parser("audit", help="audit asset provenance/license metadata")
    asset_audit.add_argument("--manifest", default=".scifig/assets/bioicons.json")
    asset_audit.set_defaults(func=_cmd_asset_audit)

    manifest = sub.add_parser("manifest", help="write a reproducibility manifest")
    manifest.add_argument("contract")
    manifest.add_argument("--renderer", required=True)
    manifest.add_argument("--renderer-version")
    manifest.add_argument("--palette")
    manifest.add_argument("--input", action="append", default=[])
    manifest.add_argument("--code", action="append", default=[])
    manifest.add_argument("--output", action="append", default=[])
    manifest.add_argument(
        "--stats",
        action="append",
        default=[],
        help="validated stats.json file(s) to hash and record",
    )
    manifest.add_argument("--package", action="append", default=[])
    manifest.add_argument("--command")
    manifest.add_argument("--fignimble-report", help="Fignimble info JSON, render plan JSON, or plan directory")
    manifest.add_argument("--biocartoon-manifest", help="BioCartoon asset manifest path (default: .scifig/assets/biocartoon.json)")
    manifest.add_argument("--project-root", default=".")
    manifest.add_argument("--write")
    manifest.set_defaults(func=_cmd_manifest)

    repro = sub.add_parser("repro-check", help="verify a reproducibility manifest")
    repro.add_argument("manifest")
    repro.add_argument("--project-root", default=".")
    repro.set_defaults(func=_cmd_repro_check)

    package = sub.add_parser("package", help="package contract, manifest, outputs, and checksums")
    package.add_argument("contract")
    package.add_argument("manifest")
    package.add_argument("--out", required=True)
    package.add_argument("--project-root", default=".")
    package.set_defaults(func=_cmd_package)

    template = sub.add_parser("template", help="reusable scientific figure templates")
    template_sub = template.add_subparsers(dest="template_command", required=True)
    template_list = template_sub.add_parser("list", help="list available templates")
    template_list.add_argument("--category")
    template_list.add_argument(
        "--status",
        choices=["ready", "adapter-ready", "scaffold-only"],
    )
    template_list.set_defaults(func=_cmd_template)
    template_show = template_sub.add_parser("show", help="show one template contract")
    template_show.add_argument("template_id")
    template_show.set_defaults(func=_cmd_template)
    template_init = template_sub.add_parser("init", help="create contract + render spec scaffold")
    template_init.add_argument("template_id")
    template_init.add_argument("figure_id")
    template_init.add_argument("--out-dir", required=True)
    template_init.add_argument(
        "--purpose",
        default="manuscript",
        choices=[
            "manuscript",
            "slides",
            "poster",
            "web",
            "report",
            "exploratory",
        ],
    )
    template_init.add_argument(
        "--claim",
        default="REPLACE_WITH_MAIN_SCIENTIFIC_CLAIM",
    )
    template_init.add_argument("--results-question")
    template_init.add_argument("--data")
    template_init.set_defaults(func=_cmd_template)

    register_orchestration_subparsers(sub)
    register_stats_subparsers(sub)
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
    ) as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
