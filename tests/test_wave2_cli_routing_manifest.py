"""Wave 2 TDD tests for adapter registry, smart routing, templates, CLI wiring, manifest, exports, and SVG->PDF."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

import scifig
from scifig.adapters import PLANNERS, dependency_findings, plan_adapter
from scifig.adapters.base import _blocking_missing_dependencies
from scifig.contract import load_contract, new_contract, save_contract
from scifig.export import set_png_dpi, svg_to_embedded_pdf
from scifig.main_cli import main as scifig_main
from scifig.manifest import (
    build_figure_manifest,
    capture_environment,
    validate_manifest,
)
from scifig.r.runtime import RRuntimeInfo
from scifig.registry import candidate_renderers, load_registry, route_renderer
from scifig.render_spec import load_render_spec
from scifig.templates import get_template_details, init_template, list_templates

ROOT = Path(__file__).resolve().parents[1]

NEW_RENDERER_IDS = (
    "ggplot2-r",
    "consort-r",
    "ggalluvial-r",
    "ggsurvfit-r",
    "forestploter-r",
    "ggraph-r",
    "shapviz-r",
    "ggtree-r",
    "plotgardener-r",
    "gt-table-r",
    "nf-metro",
    "svg-compose",
)


# ---------------------------------------------------------------------------
# 1. Adapter registration & cached R-package dependency findings
# ---------------------------------------------------------------------------


def test_all_12_new_adapters_registered_in_planners_and_registry() -> None:
    registry = load_registry(ROOT / "assets" / "render_registry.json")
    registry_by_id = {item["id"]: item for item in registry["renderers"]}
    for rid in NEW_RENDERER_IDS:
        assert rid in PLANNERS, f"Missing {rid!r} from scifig.adapters.PLANNERS"
        assert callable(PLANNERS[rid])
        assert rid in registry_by_id, f"Missing {rid!r} from assets/render_registry.json"
        assert registry_by_id[rid]["status"] == "adapter-available"
        assert registry_by_id[rid]["adapter_status"] == "available"
    # Every registered renderer has a planner
    for rid in registry_by_id:
        assert rid in PLANNERS, f"Renderer {rid!r} in registry has no planner in PLANNERS"


def test_dependency_findings_checks_r_packages_with_cached_runtime(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from scifig.adapters import base as adapter_base

    calls: list[str | None] = []

    def fake_detect_r_runtime(*, rscript=None, **_kwargs) -> RRuntimeInfo:
        calls.append(str(rscript) if rscript is not None else None)
        return RRuntimeInfo(
            available=True,
            rscript_path=str(rscript or "/usr/bin/Rscript"),
            r_version="4.3.3",
            installed_packages={"ggplot2": "3.5.1", "svglite": "2.1.3"},
        )

    adapter_base._cached_r_runtime.cache_clear()
    monkeypatch.setattr("scifig.adapters.base.shutil.which", lambda name: f"/usr/bin/{name}")
    monkeypatch.setattr("scifig.r.runtime.detect_r_runtime", fake_detect_r_runtime)

    plan = {
        "dependencies": [
            {"kind": "executable", "name": "Rscript"},
            {"kind": "r-package", "name": "ggplot2"},
            {"kind": "r-package", "name": "ggsurvfit"},
        ]
    }
    findings1 = dependency_findings(plan)
    findings2 = dependency_findings(plan)

    # Cached across calls
    assert len(calls) == 1
    assert findings1 == findings2

    # Installed ggplot2 produces no warning; missing ggsurvfit produces actionable warning
    assert not any(f["dependency"] == "ggplot2" for f in findings1)
    missing_f = [f for f in findings1 if f["dependency"] == "ggsurvfit"]
    assert len(missing_f) == 1
    assert missing_f[0]["severity"] == "warning"
    assert "install-plan" in missing_f[0]["message"]

    # Non-breaking: r-package never blocks execute_adapter_plan via _blocking_missing_dependencies
    assert _blocking_missing_dependencies(plan) == []

    # When Rscript is missing, do not crash and emit warning for Rscript + info for r-package
    monkeypatch.setattr("scifig.adapters.base.shutil.which", lambda _name: None)
    findings_no_r = dependency_findings(plan)
    assert any(f["dependency"] == "Rscript" and f["severity"] == "warning" for f in findings_no_r)
    assert any(f["dependency"] == "ggsurvfit" and f["severity"] == "info" for f in findings_no_r)
    adapter_base._cached_r_runtime.cache_clear()


# ---------------------------------------------------------------------------
# 2. Smart R-vs-Matplotlib routing + .scifig/project.yaml + CLI --backend
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("figure_type", "expected_renderer"),
    [
        # New primary defaults across all 12 new renderers
        ("consort-flow", "consort-r"),
        ("stard-flow", "consort-r"),
        ("alluvial", "ggalluvial-r"),
        ("cohort-stratification", "ggalluvial-r"),
        ("sankey-cohort", "ggalluvial-r"),
        ("lollipop-dumbbell", "ggplot2-r"),
        ("cohort-summary", "ggplot2-r"),
        ("raincloud", "ggplot2-r"),
        ("slab-interval", "ggplot2-r"),
        ("posterior-distribution", "ggplot2-r"),
        ("ridgeline", "ggplot2-r"),
        ("marginal-effects", "ggplot2-r"),
        ("decision-curve-analysis", "ggplot2-r"),
        ("causal-dag", "ggplot2-r"),
        ("contour-field", "ggplot2-r"),
        ("vector-field", "ggplot2-r"),
        ("streamlines", "ggplot2-r"),
        ("phase-portrait", "ggplot2-r"),
        ("hdr-2d-density", "ggplot2-r"),
        ("volcano-r", "ggplot2-r"),
        ("single-cell-umap", "ggplot2-r"),
        ("single-cell-dotplot", "ggplot2-r"),
        ("gsea-plot", "ggplot2-r"),
        ("gene-arrow-map", "ggplot2-r"),
        ("sequence-logo", "ggplot2-r"),
        ("scaling-law", "ggplot2-r"),
        ("calibration-curve", "ggplot2-r"),
        ("patchwork-composite", "ggplot2-r"),
        ("multipanel-r", "ggplot2-r"),
        ("faceted-ggplot", "ggplot2-r"),
        ("r-script", "ggplot2-r"),
        ("kaplan-meier-r", "ggsurvfit-r"),
        ("competing-risks", "ggsurvfit-r"),
        ("survival-risktable", "ggsurvfit-r"),
        ("forest-table-r", "forestploter-r"),
        ("subgroup-forest", "forestploter-r"),
        ("network-graph", "ggraph-r"),
        ("pathway-network", "ggraph-r"),
        ("architecture-dag", "ggraph-r"),
        ("dendrogram", "ggraph-r"),
        ("hive-plot", "ggraph-r"),
        ("arc-diagram", "ggraph-r"),
        ("shap-beeswarm", "shapviz-r"),
        ("shap-waterfall", "shapviz-r"),
        ("shap-force", "shapviz-r"),
        ("shap-dependence", "shapviz-r"),
        ("shap-importance", "shapviz-r"),
        ("phylogeny", "ggtree-r"),
        ("cladogram", "ggtree-r"),
        ("phylogeny-multi-ring", "ggtree-r"),
        ("genomic-tracks-r", "plotgardener-r"),
        ("hic-contact-map", "plotgardener-r"),
        ("gwas-locus-zoom", "plotgardener-r"),
        ("ideogram-multi-track", "plotgardener-r"),
        ("publication-table", "gt-table-r"),
        ("table1-demographics", "gt-table-r"),
        ("regression-summary-table", "gt-table-r"),
        ("table-with-sparklines", "gt-table-r"),
        ("pipeline-metro", "nf-metro"),
        ("bioinformatics-pipeline", "nf-metro"),
        ("nextflow-pipeline", "nf-metro"),
        ("computational-workflow", "nf-metro"),
        ("hybrid-svg-multipanel", "svg-compose"),
        ("r-metro-composite", "svg-compose"),
        # Preserved historical defaults
        ("roc", "matplotlib"),
        ("volcano", "matplotlib"),
        ("kaplan-meier", "matplotlib"),
        ("forest-simple", "matplotlib"),
        ("heatmap", "matplotlib"),
        ("phylogeny-circular", "pycirclize"),
        ("multipanel", "fignimble"),
        ("workflow", "drawio-vector"),
        ("forest-table", "forestplot-r"),
        ("genomic-tracks", "pygenometracks"),
    ],
)
def test_route_renderer_default_auto_routes(figure_type: str, expected_renderer: str) -> None:
    res = route_renderer(figure_type, backend="auto")
    assert res["selected"]["id"] == expected_renderer


@pytest.mark.parametrize(
    ("figure_type", "expected_r", "expected_python"),
    [
        ("kaplan-meier", "ggsurvfit-r", "matplotlib"),
        ("forest-simple", "forestploter-r", "matplotlib"),
        ("heatmap", "complexheatmap", "matplotlib"),
        ("volcano", "ggplot2-r", "matplotlib"),
        ("column-scatter", "ggplot2-r", "matplotlib"),
        ("distribution", "ggplot2-r", "matplotlib"),
        ("roc", "ggplot2-r", "matplotlib"),
        ("phylogeny-circular", "ggtree-r", "pycirclize"),
        ("cohort-flow", "consort-r", "drawio-vector"),
    ],
)
def test_route_renderer_backend_r_and_python_preferences(
    figure_type: str,
    expected_r: str,
    expected_python: str,
) -> None:
    res_r = route_renderer(figure_type, backend="r")
    assert res_r["selected"]["id"] == expected_r
    assert res_r["backend"] == "r"

    res_py = route_renderer(figure_type, backend="python")
    assert res_py["selected"]["id"] == expected_python
    assert res_py["backend"] == "python"


def test_route_renderer_reads_project_yaml_and_rejects_invalid_backend(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    with pytest.raises(ValueError, match="backend"):
        route_renderer("volcano", backend="julia")  # type: ignore[arg-type]

    proj_cfg = tmp_path / ".scifig" / "project.yaml"
    proj_cfg.parent.mkdir(parents=True)
    proj_cfg.write_text("preferred_backend: r\n", encoding="utf-8")

    monkeypatch.chdir(tmp_path)
    # Implicit discovery from .scifig/project.yaml
    assert route_renderer("volcano")["selected"]["id"] == "ggplot2-r"
    assert route_renderer("kaplan-meier")["selected"]["id"] == "ggsurvfit-r"
    # Explicit override beats project.yaml
    assert route_renderer("volcano", backend="auto")["selected"]["id"] == "matplotlib"
    assert route_renderer("volcano", backend="python")["selected"]["id"] == "matplotlib"
    assert route_renderer("volcano", preferred="matplotlib")["selected"]["id"] == "matplotlib"

    # CLI route --backend flag
    assert scifig_main(["route", "kaplan-meier", "--backend", "r"]) == 0
    cli_r = json.loads(capsys.readouterr().out)
    assert cli_r["selected"]["id"] == "ggsurvfit-r"

    assert scifig_main(["route", "kaplan-meier", "--backend", "python"]) == 0
    cli_py = json.loads(capsys.readouterr().out)
    assert cli_py["selected"]["id"] == "matplotlib"


# ---------------------------------------------------------------------------
# 3. Expanded template catalog (60+ pretty-printed) & scaffolding
# ---------------------------------------------------------------------------


def test_template_catalog_pretty_printed_expanded_and_plannable(tmp_path: Path) -> None:
    raw_text = (ROOT / "templates" / "catalog.json").read_text(encoding="utf-8")
    assert len(raw_text.splitlines()) > 100, "templates/catalog.json must be pretty-printed with indent=2"

    templates = list_templates()
    assert len(templates) >= 60, f"Expected 60+ templates, found {len(templates)}"

    new_ids = (
        "consort-flow",
        "alluvial-flow",
        "lollipop-dumbbell",
        "raincloud",
        "ridgeline",
        "decision-curve-analysis",
        "calibration-curve-r",
        "causal-dag",
        "contour-field",
        "volcano-r",
        "single-cell-umap",
        "scaling-law",
        "kaplan-meier-r",
        "competing-risks",
        "subgroup-forest",
        "network-graph",
        "shap-beeswarm",
        "shap-waterfall",
        "phylogeny-multi-ring",
        "genomic-tracks-r",
        "table1-demographics",
        "pipeline-metro",
        "hybrid-svg-multipanel",
    )
    by_id = {t["id"]: t for t in templates}
    for tid in new_ids:
        assert tid in by_id, f"Missing new template {tid!r}"
        entry = by_id[tid]
        assert entry["status"] == "adapter-ready"
        assert entry["renderer_id"] in PLANNERS
        cands = {c["id"] for c in candidate_renderers(entry["figure_type"])}
        assert entry["renderer_id"] in cands, (
            f"Template {tid!r} renderer {entry['renderer_id']!r} not registered for figure_type {entry['figure_type']!r}"
        )

        details = get_template_details(tid)
        assert details["cli_example"]

        fig_dir = tmp_path / tid
        init_res = init_template(tid, f"fig_{tid}", fig_dir, claim=f"Claim for {tid}")
        contract = load_contract(init_res["contract"])
        spec = load_render_spec(init_res["render_spec"])
        assert contract["renderer"]["selected"] == entry["renderer_id"]
        assert spec["renderer_id"] == entry["renderer_id"]
        plan = plan_adapter(spec, fig_dir / "plan")
        assert plan["renderer_id"] == entry["renderer_id"]
        assert plan["executed"] is False


# ---------------------------------------------------------------------------
# 4. CLI wiring: scifig r ..., scifig compose ..., scifig audit --editorial --check-parity
# ---------------------------------------------------------------------------


def test_cli_r_subcommands_wired(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert scifig_main(["r", "catalog", "--domain", "oncology"]) == 0
    cat_out = json.loads(capsys.readouterr().out)
    assert cat_out["count"] >= 5

    plan_file = tmp_path / "install_r.R"
    assert scifig_main(["r", "install-plan", "--tiers", "core", "--out", str(plan_file)]) == 0
    plan_out = json.loads(capsys.readouterr().out)
    assert plan_out["executed"] is False
    assert plan_file.is_file() and "ggplot2" in plan_file.read_text(encoding="utf-8")

    theme_file = tmp_path / "scifig_theme.R"
    assert scifig_main(["r", "init-theme", "--out", str(theme_file)]) == 0
    theme_out = json.loads(capsys.readouterr().out)
    assert theme_out["ok"] is True
    assert theme_file.is_file()

    assert scifig_main(["help", "r", "doctor"]) == 0
    assert "doctor" in capsys.readouterr().out


def test_cli_compose_subcommands_wired(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    panel_svg = tmp_path / "panel_a.svg"
    panel_svg.write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" width="120pt" height="60pt" viewBox="0 0 120 60">'
        '<rect x="4" y="4" width="112" height="52" fill="#0F4D92"/>'
        "</svg>",
        encoding="utf-8",
    )
    compose_spec = tmp_path / "compose.yaml"
    compose_spec.write_text(
        yaml.safe_dump(
            {
                "schema_version": 1,
                "figure_id": "cli_plate",
                "layout": {"mode": "vertical_stack", "width_mm": 120.0},
                "panels": [{"id": "A", "label": "A", "backend": "raw-svg", "svg": str(panel_svg)}],
                "export": {"formats": ["svg"], "export_modules": False},
            }
        ),
        encoding="utf-8",
    )

    assert scifig_main(["compose", "inspect-anchors", str(panel_svg)]) == 0
    insp = json.loads(capsys.readouterr().out)
    assert insp["backend"] == "raw-svg"
    assert insp["width_pt"] == pytest.approx(120.0)

    out_dir = tmp_path / "built"
    assert scifig_main(["compose", "build", str(compose_spec), "--out-dir", str(out_dir), "--no-modules"]) == 0
    built = json.loads(capsys.readouterr().out)
    assert built["figure_id"] == "cli_plate"
    assert Path(built["composite"]["svg"]).is_file()

    assert scifig_main(["help", "compose", "build"]) == 0
    assert "compose.yaml" in capsys.readouterr().out


def test_cli_audit_editorial_and_check_parity_flags(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    # Editorial check is opt-in: "a) Survival curve" passes without --editorial, warns with --editorial
    ed_svg = tmp_path / "editorial_check.svg"
    ed_svg.write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" width="88mm" height="40mm" viewBox="0 0 880 400">'
        '<text x="20" y="60" font-size="24" font-weight="700" fill="#111827">a) Survival curve</text>'
        "</svg>",
        encoding="utf-8",
    )
    assert scifig_main(["audit", str(ed_svg), "--strict"]) == 0
    capsys.readouterr()

    rc = scifig_main(["audit", str(ed_svg), "--editorial", "--strict"])
    assert rc == 2
    ed_report = json.loads(capsys.readouterr().out)
    codes = [f["code"] for rep in ed_report["reports"] for f in rep.get("findings", [])]
    assert "panel_letter_with_title" in codes

    # Cross-format parity via CLI
    pymupdf = pytest.importorskip("pymupdf")
    clean_svg = tmp_path / "parity.svg"
    clean_pdf = tmp_path / "parity.pdf"
    clean_png = tmp_path / "parity.png"
    clean_svg.write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" width="88mm" height="40mm" viewBox="0 0 880 400">'
        '<rect x="0" y="0" width="880" height="400" fill="#FFFFFF"/>'
        '<rect x="30" y="30" width="200" height="100" fill="#0F4D92"/>'
        '<text x="40" y="250" font-size="24" fill="#111827">Cohort n = 42</text>'
        "</svg>",
        encoding="utf-8",
    )
    svg_to_embedded_pdf(clean_svg, clean_pdf, units_per_mm=10.0)
    with pymupdf.open(clean_pdf) as doc:
        doc[0].get_pixmap(dpi=300, alpha=False).save(clean_png)
    set_png_dpi(clean_png, 300)

    rc_par = scifig_main(["audit", str(clean_svg), str(clean_pdf), str(clean_png), "--check-parity"])
    assert rc_par == 0
    par_report = json.loads(capsys.readouterr().out)
    assert "parity" in par_report
    assert par_report["parity"]["kind"] == "format_parity"


# ---------------------------------------------------------------------------
# 5. Manifest capture_environment(include_r=...) + external tools
# ---------------------------------------------------------------------------


def test_capture_environment_optional_r_and_external_tools(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Default call: fast, no R probe, includes compose/metro package keys
    def fail_if_called(*_a, **_kw):
        raise AssertionError("capture_r_environment should NOT be called when include_r=False")

    monkeypatch.setattr("scifig.r.bridge.capture_r_environment", fail_if_called)
    env_default = capture_environment()
    assert "r_environment" not in env_default
    for pkg in ("cairosvg", "resvg-py", "nf-metro"):
        assert pkg in env_default["packages"]

    # Opt-in include_r=True populates r_environment + external_tools
    fake_r_env = {
        "schema_version": 1,
        "available": True,
        "rscript_path": "/usr/bin/Rscript",
        "r_version": "4.3.3",
        "packages": {"ggplot2": "3.5.1"},
        "snapshot_sha256": "a" * 64,
    }
    monkeypatch.setattr("scifig.r.bridge.capture_r_environment", lambda **_kw: fake_r_env)
    env_with_r = capture_environment(include_r=True)
    assert env_with_r["r_environment"] == fake_r_env
    assert "external_tools" in env_with_r
    assert env_with_r["external_tools"]["Rscript"] == "4.3.3"

    # Manifest with include_r=True passes JSON schema validation
    c = new_contract("fig_r_manifest", purpose="manuscript", claim="R manifest test.")
    c_path = save_contract(c, tmp_path / "contract.yaml")
    out_svg = tmp_path / "fig.svg"
    out_svg.write_text("<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 10 10'/>", encoding="utf-8")
    manifest = build_figure_manifest(
        c_path,
        renderer_id="ggplot2-r",
        output_files=[out_svg],
        project_root=tmp_path,
        include_r=True,
    )
    validate_manifest(manifest)
    assert manifest["environment"]["r_environment"]["r_version"] == "4.3.3"


# ---------------------------------------------------------------------------
# 6. Top-level additive public exports & lazy-import guarantee
# ---------------------------------------------------------------------------


def test_top_level_exports_and_identity() -> None:
    from scifig.compose import CompositeCanvas
    from scifig.journal import JournalSpec
    from scifig.palette import PaperPalette
    from scifig.qc import audit_against_journal_profile, audit_format_parity, audit_svg
    from scifig.tokens import StyleTokens, resolve_style_tokens

    expected = {
        "audit_svg": audit_svg,
        "audit_against_journal_profile": audit_against_journal_profile,
        "audit_format_parity": audit_format_parity,
        "StyleTokens": StyleTokens,
        "resolve_style_tokens": resolve_style_tokens,
        "JournalSpec": JournalSpec,
        "PaperPalette": PaperPalette,
        "CompositeCanvas": CompositeCanvas,
    }
    for name, obj in expected.items():
        assert name in scifig.__all__, f"{name!r} missing from scifig.__all__"
        assert getattr(scifig, name) is obj

    # Verify fresh subprocess import of scifig keeps optional packages unloaded
    # (note: PIL is imported internally by core dependency matplotlib).
    proc = subprocess.run(
        [
            sys.executable,
            "-c",
            "import sys, scifig; "
            "bad = [m for m in ('scipy','statsmodels','lifelines','pymupdf','fitz','cairosvg','resvg_py','fignimble','nf_metro','pptx') if m in sys.modules]; "
            "assert not bad, f'Eagerly imported: {bad}'",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr or proc.stdout

    # Verify importing all new subpackages keeps every optional dependency unloaded.
    proc_sub = subprocess.run(
        [
            sys.executable,
            "-c",
            "import sys, scifig.tokens, scifig.registry, scifig.qc, scifig.r, scifig.compose, scifig.adapters; "
            "bad = [m for m in ('scipy','statsmodels','lifelines','pymupdf','fitz','cairosvg','resvg_py','fignimble','nf_metro','pptx') if m in sys.modules]; "
            "assert not bad, f'Eagerly imported by subpackages: {bad}'",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc_sub.returncode == 0, proc_sub.stderr or proc_sub.stdout


# ---------------------------------------------------------------------------
# 7. Hardened svg_to_embedded_pdf: light-dark() rejection/warning & nested <svg>
# ---------------------------------------------------------------------------


def test_svg_to_embedded_pdf_rejects_and_resolves_light_dark(tmp_path: Path) -> None:
    pytest.importorskip("pymupdf")
    svg_ld = tmp_path / "light_dark.svg"
    svg_ld.write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" width="88mm" height="40mm" viewBox="0 0 880 400">'
        "<style>.box { fill: light-dark(#0F4D92, #60A5FA); }</style>"
        '<rect class="box" x="10" y="10" width="200" height="100"/>'
        '<text x="40" y="200" font-size="24" fill="#111827">Pipeline step</text>'
        "</svg>",
        encoding="utf-8",
    )
    out_pdf = tmp_path / "light_dark.pdf"

    # Default rejects light-dark() cleanly
    with pytest.raises(ValueError, match="light-dark"):
        svg_to_embedded_pdf(svg_ld, out_pdf, units_per_mm=10.0)

    # Opt-in resolve_light_dark=True warns and exports valid PDF
    with pytest.warns(UserWarning, match="light-dark"):
        svg_to_embedded_pdf(svg_ld, out_pdf, units_per_mm=10.0, resolve_light_dark=True)
    assert out_pdf.is_file() and out_pdf.stat().st_size > 200


def test_svg_to_embedded_pdf_handles_nested_svg_viewport_coordinates(tmp_path: Path) -> None:
    pymupdf = pytest.importorskip("pymupdf")
    nested_svg = tmp_path / "nested.svg"
    # Root: 100mm x 50mm, viewBox="0 0 1000 500" -> scale_pt = 72 / 254 (~0.28346 pt per root unit)
    # Nested <svg> at (x=500, y=100) of size 400x200 with viewBox="0 0 200 100" -> 2x local scale!
    # Text at nested (x=50, y=50) font-size="20":
    #   root coords = (500 + 50*2, 100 + 50*2) = (600, 200) -> PDF pt = (600 * 72/254, 200 * 72/254) = (170.08, 56.69)
    #   font size in pt = 20 * 2 * (72/254) = 11.34 pt
    nested_svg.write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" width="100mm" height="50mm" viewBox="0 0 1000 500">'
        '<rect x="0" y="0" width="1000" height="500" fill="#FFFFFF"/>'
        '<svg x="500" y="100" width="400" height="200" viewBox="0 0 200 100">'
        '<rect x="0" y="0" width="200" height="100" fill="#F8FAFC"/>'
        '<text x="50" y="50" font-size="20" fill="#111827">NestedPanel</text>'
        "</svg>"
        "</svg>",
        encoding="utf-8",
    )
    out_pdf = tmp_path / "nested.pdf"
    svg_to_embedded_pdf(nested_svg, out_pdf, units_per_mm=10.0)

    with pymupdf.open(out_pdf) as doc:
        page = doc[0]
        words = page.get_text("words")
        match = [w for w in words if "NestedPanel" in w[4]]
        assert match, f"Expected NestedPanel in extracted PDF text, got {words}"
        x0, y0, _x1, y1, _txt, *_ = match[0]
        expected_x_pt = 600.0 * (72.0 / 254.0)  # ~170.08 pt
        expected_y_pt = 200.0 * (72.0 / 254.0)  # ~56.69 pt (baseline)
        # x0 should be close to expected_x_pt (well into the right half of the 283.46pt page, NOT at 14pt!)
        assert abs(x0 - expected_x_pt) < 6.0, f"Expected x0 near {expected_x_pt:.1f}, got {x0:.1f}"
        # y0..y1 box should straddle/sit near expected_y_pt
        assert y0 < expected_y_pt + 5.0 and y1 > expected_y_pt - 5.0, (
            f"Expected y box near baseline {expected_y_pt:.1f}, got ({y0:.1f}, {y1:.1f})"
        )
        # Check font size via rawdict/dict spans (~11.34 pt, NOT 5.67 pt)
        spans = [
            sp
            for blk in page.get_text("dict")["blocks"]
            for ln in blk.get("lines", [])
            for sp in ln.get("spans", [])
            if "NestedPanel" in sp.get("text", "")
        ]
        assert spans
        assert spans[0]["size"] == pytest.approx(40.0 * 72.0 / 254.0, abs=0.8)
