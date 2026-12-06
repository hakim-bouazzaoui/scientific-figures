"""Tier 1 E2E Feature Coverage — Wave 1 Editorial/Parity QC, Lazy Imports, R Catalog & Smart Routing."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from e2e_tests.helpers import (
    assert_valid_pdf,
    assert_valid_png,
    assert_valid_svg,
    run_python_with_blocked_modules,
    run_scifig_cli,
)

pytestmark = [pytest.mark.e2e, pytest.mark.tier1]


def _collect_finding_codes(audit_payload: dict[str, Any]) -> set[str]:
    codes: set[str] = set()
    for report in audit_payload.get("reports", []):
        for finding in report.get("findings", []):
            code = finding.get("code")
            if isinstance(code, str):
                codes.add(code)
    return codes


# ---------------------------------------------------------------------------
# 1. Subprocess CLI `scifig audit --editorial --check-parity --strict`
# ---------------------------------------------------------------------------


def test_t1_audit_cli_editorial_defects_vs_clean_plate(tmp_path: Path) -> None:
    """CLI `scifig audit --editorial --check-parity --strict` exits 2 on Wave 1 defects and 0 on clean SVG."""
    defect_svg = tmp_path / "defect_plate.svg"
    defect_svg.write_text(
        """<?xml version="1.0" encoding="UTF-8"?>
<svg xmlns="http://www.w3.org/2000/svg" width="160mm" height="90mm" viewBox="0 0 604.72 340.16">
  <style>
    .accent { stroke: light-dark(#0F4D92, #93C5FD); fill: var(--panel-tint); }
  </style>
  <rect x="0" y="0" width="604.72" height="340.16" fill="#FFFFFF"/>
  <!-- Editorial defect: panel letter combined with inline title banner -->
  <text x="16" y="24" font-family="Liberation Sans" font-size="11" font-weight="bold" fill="#111827">A. Cohort Stratification</text>
  <!-- Editorial defect: full-width neutral muted decorative divider line -->
  <line x1="12" y1="42" x2="592" y2="42" stroke="#CBD5E1" stroke-width="1"/>
  <!-- Editorial defect: 3 uniform light-filled stroked rounded cards -->
  <rect x="20" y="56" width="170" height="72" rx="8" ry="8" fill="#F8FAFC" stroke="#CBD5E1" stroke-width="1"/>
  <rect x="215" y="56" width="170" height="72" rx="8" ry="8" fill="#F8FAFC" stroke="#CBD5E1" stroke-width="1"/>
  <rect x="410" y="56" width="170" height="72" rx="8" ry="8" fill="#F8FAFC" stroke="#CBD5E1" stroke-width="1"/>
  <!-- Always-on text hygiene defects: placeholder, typography tic, tool watermark -->
  <text x="32" y="88" font-family="Liberation Sans" font-size="9" fill="#111827">Arm A -> Arm B — TBD</text>
  <text x="424" y="88" font-family="Liberation Sans" font-size="8" fill="#475569">Created with BioRender</text>
  <!-- Composition defects: duplicate IDs + nested opaque background rect -->
  <svg x="20" y="150" width="260" height="160" viewBox="0 0 260 160">
    <defs><clipPath id="dup_clip"><rect x="0" y="0" width="260" height="160"/></clipPath></defs>
    <rect x="0" y="0" width="260" height="160" fill="#FFFFFF"/>
    <text x="18" y="80" font-family="Liberation Sans" font-size="9" fill="#111827">Panel value 1</text>
  </svg>
  <svg x="310" y="150" width="260" height="160" viewBox="0 0 260 160">
    <defs><clipPath id="dup_clip"><rect x="0" y="0" width="260" height="160"/></clipPath></defs>
    <text x="18" y="80" font-family="Liberation Sans" font-size="9" fill="#111827">Panel value 2</text>
  </svg>
</svg>
""",
        encoding="utf-8",
    )

    defect_res = run_scifig_cli(
        ["audit", str(defect_svg), "--editorial", "--check-parity", "--strict"],
        cwd=tmp_path,
    )
    assert defect_res.returncode == 2, (
        f"Expected exit code 2 on defective plate, got {defect_res.returncode}.\n"
        f"stdout={defect_res.stdout!r}\nstderr={defect_res.stderr!r}"
    )
    defect_payload = defect_res.json_stdout()
    assert defect_payload["editorial"] is True
    assert defect_payload["check_parity"] is True
    assert defect_payload["strict"] is True
    codes = _collect_finding_codes(defect_payload)
    expected_codes = {
        "panel_letter_with_title",
        "decorative_divider_line",
        "uniform_rounded_cards",
        "svg_unsupported_css",
        "placeholder_text",
        "llm_typography_tic",
        "tool_watermark",
        "duplicate_svg_ids",
        "nested_svg_opaque_bg_rect",
    }
    missing_codes = expected_codes - codes
    assert not missing_codes, f"Expected audit codes missing: {sorted(missing_codes)}; actual={sorted(codes)}"

    # Clean plate with standalone bold panel letters painted last + scientific false-positive immunity strings
    clean_svg = tmp_path / "clean_plate.svg"
    clean_svg.write_text(
        """<?xml version="1.0" encoding="UTF-8"?>
<svg xmlns="http://www.w3.org/2000/svg" width="160mm" height="90mm" viewBox="0 0 604.72 340.16">
  <rect x="0" y="0" width="604.72" height="340.16" fill="#FFFFFF"/>
  <svg x="24" y="20" width="260" height="290" viewBox="0 0 260 290">
    <defs><clipPath id="p1_clip"><rect x="0" y="0" width="260" height="290"/></clipPath></defs>
    <line x1="40" y1="240" x2="230" y2="240" stroke="#1E293B" stroke-width="1"/>
    <line x1="40" y1="40" x2="40" y2="240" stroke="#1E293B" stroke-width="1"/>
    <rect x="65" y="120" width="44" height="120" fill="#0F4D92"/>
    <rect x="145" y="75" width="44" height="165" fill="#B64342"/>
    <text x="135" y="266" text-anchor="middle" font-family="Liberation Sans" font-size="9" fill="#111827">|log2FC| on chrX (--only_analysis)</text>
    <text x="135" y="282" text-anchor="middle" font-family="Liberation Sans" font-size="8" fill="#475569">a control sample vs treated cohort</text>
  </svg>
  <svg x="316" y="20" width="260" height="290" viewBox="0 0 260 290">
    <defs><clipPath id="p2_clip"><rect x="0" y="0" width="260" height="290"/></clipPath></defs>
    <line x1="40" y1="240" x2="230" y2="240" stroke="#1E293B" stroke-width="1"/>
    <line x1="40" y1="40" x2="40" y2="240" stroke="#1E293B" stroke-width="1"/>
    <polyline points="50,210 110,165 170,115 220,85" fill="none" stroke="#1F7A8C" stroke-width="1.5"/>
    <text x="135" y="266" text-anchor="middle" font-family="Liberation Sans" font-size="9" fill="#111827">Follow-up (months, p = 0.012)</text>
  </svg>
  <text x="10" y="18" font-family="Liberation Sans" font-size="12" font-weight="bold" fill="#111827">a</text>
  <text x="302" y="18" font-family="Liberation Sans" font-size="12" font-weight="bold" fill="#111827">b</text>
</svg>
""",
        encoding="utf-8",
    )

    clean_res = run_scifig_cli(
        ["audit", str(clean_svg), "--editorial", "--check-parity", "--strict"],
        cwd=tmp_path,
    )
    clean_payload = clean_res.assert_ok()
    assert clean_payload["summary"]["error"] == 0
    assert clean_payload["summary"]["warning"] == 0
    assert _collect_finding_codes(clean_payload) == set()


@pytest.mark.requires_qc
def test_t1_audit_cli_cross_format_parity_clean_and_defect(tmp_path: Path) -> None:
    """CLI `scifig audit --editorial --check-parity --strict` checks SVG/PDF/PNG parity end-to-end."""
    import matplotlib as mpl
    from matplotlib.figure import Figure

    from scifig.export import finalize_figure
    from scifig.tokens import resolve_style_tokens, to_matplotlib_rc

    tokens = resolve_style_tokens(
        purpose="manuscript",
        domain_profile="biomedical",
        width_mm=120.0,
        height_mm=75.0,
    )
    rc = to_matplotlib_rc(tokens)

    clean_dir = tmp_path / "clean_bundle"
    clean_dir.mkdir()
    with mpl.rc_context(rc):
        fig = Figure(figsize=(120.0 / 25.4, 75.0 / 25.4), facecolor="#FFFFFF")
        ax = fig.add_subplot(111)
        ax.bar(["Control", "Treated"], [3.8, 7.4], color=["#0F4D92", "#B64342"], width=0.52)
        ax.set_ylabel("Response score (AU)")
        ax.set_xlabel("Treatment arm")
        ax.set_ylim(0, 9.5)
        fig.subplots_adjust(left=0.16, right=0.95, top=0.90, bottom=0.18)
        finalize_figure(
            fig,
            clean_dir / "fig_clean",
            formats=("svg", "pdf", "png"),
            dpi=300,
        )

    svg_p = clean_dir / "fig_clean.svg"
    pdf_p = clean_dir / "fig_clean.pdf"
    png_p = clean_dir / "fig_clean.png"
    assert_valid_svg(svg_p)
    assert_valid_pdf(pdf_p)
    assert_valid_png(png_p, expected_dpi=300)

    clean_res = run_scifig_cli(
        [
            "audit",
            str(svg_p),
            str(pdf_p),
            str(png_p),
            "--editorial",
            "--check-parity",
            "--min-dpi",
            "300",
            "--strict",
        ],
        cwd=tmp_path,
    )
    clean_payload = clean_res.assert_ok()
    assert clean_payload["summary"]["error"] == 0
    assert clean_payload["summary"]["warning"] == 0
    parity = clean_payload["parity"]
    assert parity["text_recall"] is not None and parity["text_recall"] >= 0.90
    assert parity["pixel_mae"] is not None and parity["pixel_mae"] <= 6.0

    # Create a deliberately mismatched sibling PDF (different dimensions + different text) -> parity failure (exit 2)
    bad_dir = tmp_path / "bad_bundle"
    bad_dir.mkdir()
    with mpl.rc_context(rc):
        fig_bad = Figure(figsize=(80.0 / 25.4, 50.0 / 25.4), facecolor="#FFFFFF")
        ax_bad = fig_bad.add_subplot(111)
        ax_bad.plot([1, 2, 3], [9, 2, 8], color="#1F7A8C", linewidth=2.5)
        ax_bad.set_ylabel("Unrelated metric")
        ax_bad.set_xlabel("Different axis")
        fig_bad.subplots_adjust(left=0.22, right=0.94, top=0.90, bottom=0.22)
        finalize_figure(fig_bad, bad_dir / "fig_bad", formats=("pdf",), dpi=300)

    mismatch_res = run_scifig_cli(
        [
            "audit",
            str(svg_p),
            str(bad_dir / "fig_bad.pdf"),
            str(png_p),
            "--editorial",
            "--check-parity",
            "--strict",
        ],
        cwd=tmp_path,
    )
    assert mismatch_res.returncode == 2
    mismatch_payload = mismatch_res.json_stdout()
    mismatch_codes = _collect_finding_codes(mismatch_payload)
    assert "parity_dimension_mismatch" in mismatch_codes
    assert "parity_text_loss" in mismatch_codes or "parity_visual_divergence" in mismatch_codes


# ---------------------------------------------------------------------------
# 2. Lazy-import guarantee via `run_python_with_blocked_modules`
# ---------------------------------------------------------------------------


def test_t1_lazy_imports_audit_svg_and_style_tokens_with_optional_modules_blocked(
    tmp_path: Path,
) -> None:
    """`scifig.qc.audit_svg` & `scifig.tokens.resolve_style_tokens` work with optional backends blocked."""
    svg_path = tmp_path / "lazy_test.svg"
    svg_path.write_text(
        """<?xml version="1.0" encoding="UTF-8"?>
<svg xmlns="http://www.w3.org/2000/svg" width="120mm" height="70mm" viewBox="0 0 453.54 264.57">
  <rect x="0" y="0" width="453.54" height="264.57" fill="#FFFFFF"/>
  <text x="16" y="24" font-family="Liberation Sans" font-size="11" font-weight="bold" fill="#111827">a</text>
  <text x="48" y="132" font-family="Liberation Sans" font-size="9" fill="#111827">Biomarker score (n = 24)</text>
</svg>
""",
        encoding="utf-8",
    )

    tokens_out = tmp_path / "tokens.json"
    code = f"""
import json
from pathlib import Path
from scifig.qc import audit_svg
from scifig.tokens import resolve_style_tokens, tokens_to_dict, write_style_tokens

report = audit_svg(Path({str(svg_path)!r}), editorial=True)
assert report["kind"] == "svg"
assert report["findings"] == [], f"Unexpected findings: {{report['findings']}}"

tok = resolve_style_tokens(
    purpose="manuscript",
    domain_profile="biomedical",
    width_mm=170.0,
    height_mm=110.0,
)
tok_dict = tokens_to_dict(tok)
assert tok_dict["schema_version"] == 1
assert tok_dict["geometry"]["width_mm"] == 170.0
written = write_style_tokens(tok, Path({str(tokens_out)!r}))
assert written.is_file()
print(json.dumps({{"ok": True, "family": tok_dict["typography"]["resolved_family"], "findings": len(report["findings"])}}))
"""
    # 1. Full package import path: pymupdf, cairosvg, resvg_py blocked (PIL is a hard dep of core matplotlib)
    proc_pkg = run_python_with_blocked_modules(
        code,
        blocked=("pymupdf", "fitz", "cairosvg", "resvg_py"),
        cwd=tmp_path,
    )
    assert proc_pkg.returncode == 0, (
        f"Blocked-module package run failed:\nstdout={proc_pkg.stdout}\nstderr={proc_pkg.stderr}"
    )
    payload = json.loads(proc_pkg.stdout.strip())
    assert payload["ok"] is True
    assert payload["findings"] == 0
    assert tokens_out.is_file()

    # 2. Isolated submodule guarantee (bypassing scifig/__init__.py eager Matplotlib exports):
    #    both scifig.qc.audit_svg and scifig.tokens.resolve_style_tokens work with
    #    pymupdf, PIL, cairosvg, resvg_py, AND matplotlib all blocked!
    import scifig

    pkg_dir = str(Path(scifig.__file__).resolve().parent)
    isolated_tokens_out = tmp_path / "tokens_isolated.json"
    isolated_code = f"""
import json, sys, types
from pathlib import Path

pkg = types.ModuleType("scifig")
pkg.__path__ = [{pkg_dir!r}]
sys.modules["scifig"] = pkg

from scifig.qc import audit_svg
from scifig.tokens import resolve_style_tokens, tokens_to_dict, write_style_tokens

report = audit_svg(Path({str(svg_path)!r}), editorial=True)
assert report["kind"] == "svg"
assert report["findings"] == [], f"Unexpected findings: {{report['findings']}}"

tok = resolve_style_tokens(
    purpose="manuscript",
    domain_profile="biomedical",
    width_mm=170.0,
    height_mm=110.0,
)
tok_dict = tokens_to_dict(tok)
assert tok_dict["schema_version"] == 1
assert tok_dict["geometry"]["width_mm"] == 170.0
written = write_style_tokens(tok, Path({str(isolated_tokens_out)!r}))
assert written.is_file()
print(json.dumps({{"ok": True, "width_mm": tok_dict["geometry"]["width_mm"], "findings": len(report["findings"])}}))
"""
    proc_iso = run_python_with_blocked_modules(
        isolated_code,
        blocked=("pymupdf", "fitz", "PIL", "cairosvg", "resvg_py", "matplotlib"),
        cwd=tmp_path,
    )
    assert proc_iso.returncode == 0, (
        f"Isolated blocked-module run failed:\nstdout={proc_iso.stdout}\nstderr={proc_iso.stderr}"
    )
    iso_payload = json.loads(proc_iso.stdout.strip())
    assert iso_payload["ok"] is True
    assert iso_payload["findings"] == 0
    assert isolated_tokens_out.is_file()


# ---------------------------------------------------------------------------
# 3. Subprocess CLI R catalog, read-only install-plan & smart routing
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("domain", "expected_packages"),
    [
        ("oncology", {"consort", "ggalluvial", "ggsurvfit", "forestploter", "maftools", "ComplexHeatmap"}),
        ("machine-learning", {"shapviz", "ggdag", "DALEX", "yardstick", "ggdist"}),
        ("mathematics", {"metR", "geomtextpath", "ggraph", "ggdensity", "latex2exp"}),
    ],
)
def test_t1_r_catalog_cli_by_domain(
    tmp_path: Path,
    domain: str,
    expected_packages: set[str],
) -> None:
    """Subprocess CLI `scifig r catalog --domain <domain>` returns verified domain packages."""
    res = run_scifig_cli(["r", "catalog", "--domain", domain], cwd=tmp_path)
    payload = res.assert_ok()
    assert payload["count"] == len(payload["packages"])
    assert payload["count"] >= len(expected_packages)
    names = {pkg["name"] for pkg in payload["packages"]}
    missing = expected_packages - names
    assert not missing, f"Domain {domain!r} missing expected packages {sorted(missing)}; got {sorted(names)}"
    for pkg in payload["packages"]:
        assert domain in [d.lower() for d in pkg["domains"]]
        assert pkg["repo"] in ("CRAN", "Bioconductor")
        assert pkg["license"]


def test_t1_r_install_plan_cli_read_only(tmp_path: Path) -> None:
    """Subprocess CLI `scifig r install-plan --tiers core ml_dl_interpretability` emits read-only R script."""
    res = run_scifig_cli(
        ["r", "install-plan", "--tiers", "core", "ml_dl_interpretability"],
        cwd=tmp_path,
    )
    assert res.returncode == 0, f"install-plan failed: stderr={res.stderr!r}"
    script = res.stdout
    assert "install_dependencies_silently = FALSE" in script
    assert "install.packages(" in script
    for pkg in ("ggplot2", "svglite", "patchwork", "shapviz", "ggdag"):
        assert f'"{pkg}"' in script, f"Expected package {pkg!r} in install-plan output"

    # Also verify --out writes the script without executing it
    out_script = tmp_path / "install_ml_r.R"
    res_out = run_scifig_cli(
        ["r", "install-plan", "--tiers", "core", "ml_dl_interpretability", "--out", str(out_script)],
        cwd=tmp_path,
    )
    out_payload = res_out.assert_ok()
    assert out_payload["ok"] is True
    assert out_payload["executed"] is False
    assert out_script.is_file()
    assert out_script.read_text(encoding="utf-8") == script


@pytest.mark.parametrize(
    ("route_args", "expected_renderer", "expected_backend"),
    [
        (["route", "raincloud"], "ggplot2-r", "auto"),
        (["route", "volcano", "--backend", "r"], "ggplot2-r", "r"),
        (["route", "volcano"], "matplotlib", "auto"),
        (["route", "shap-beeswarm"], "shapviz-r", "auto"),
        (["route", "consort-flow"], "consort-r", "auto"),
    ],
)
def test_t1_smart_routing_cli(
    tmp_path: Path,
    route_args: list[str],
    expected_renderer: str,
    expected_backend: str,
) -> None:
    """Subprocess CLI `scifig route ...` resolves smart R-vs-Python defaults and explicit --backend."""
    res = run_scifig_cli(route_args, cwd=tmp_path)
    payload = res.assert_ok()
    assert payload["selected"]["id"] == expected_renderer
    assert payload["backend"] == expected_backend
    assert payload["install_dependencies_silently"] is False
