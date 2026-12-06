"""Tier 4 Scenario 8 — Pure-Vector Multi-Backend R svglite + Vector Composition, Strict Editorial/Parity QC & Provenance.

Covers two complementary end-to-end tests:
1. Always-run deterministic E2E (zero R / zero optional rasterizers required):
   - Synthesizes a multi-panel R-svglite SVG (with `.svglite` CSS, opaque background `<rect>`,
     un-namespaced `id="cp01"`, `<polyline>` missing `fill: none`) plus a secondary vector
     schematic SVG (with `light-dark(...)`, `var(--...)`, duplicate `id="cp01"`, opaque `<rect>`).
   - Verifies subprocess CLI `scifig audit --editorial --check-parity --strict` exits 2 on a
     defective composite containing `panel_letter_with_title`, `decorative_divider_line`,
     `light-dark()`, `nested_svg_opaque_bg_rect`, and `duplicate_svg_ids`.
   - Composes the raw synthetic panels cleanly via subprocess CLI `scifig compose build` (including
     DOM sanitization, ID namespacing, `.svglite` CSS scoping, built-in 2D orthographic vector icon
     overlay, standalone constitutive module export, and `geometry.json`).
   - Verifies `scifig audit --editorial --check-parity --strict` exits 0 with 0 findings.
   - Locks provenance via `scifig manifest` and verifies `scifig repro-check` exits 0 on intact
     outputs and exits 2 when the composite SVG is tampered with.
2. Live R + CairoSVG + resvg_py E2E (`@pytest.mark.requires_r("ggplot2", "svglite", "patchwork",
   "ggalluvial", "jsonlite")` + `@pytest.mark.requires_svg_render` + `@pytest.mark.requires_qc`):
   - Materializes `StyleTokens` JSON (`style-tokens.json`) + packaged `r/scifig_theme.R`.
   - Executes real `Rscript` via `scifig.r.run_r_script(..., forbid_rplots_pdf=True)` to render
     two transparent pure-vector `svglite` clinical/statistical panels:
     Panel A (`ggalluvial` cohort stratification flow) + Panel B (`patchwork` 2-subpanel clinical
     biomarker comparison).
   - Composes a pure-vector multi-format plate via subprocess CLI `scifig compose build`
     (SVG + CairoSVG PDF + 300-DPI `resvg_py` PNG + standalone modules + `geometry.json`).
   - Verifies `scifig audit --editorial --check-parity --min-dpi 300 --strict` exits 0 with
     **0 findings** across all formats and parity checks.
   - Verifies `scifig manifest --include-r` locks the R version, package versions, and output
     SHA-256 hashes, and `scifig repro-check` exits 0.
"""

from __future__ import annotations

import json
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

import pytest
import yaml

from e2e_tests.helpers import (
    assert_valid_pdf,
    assert_valid_png,
    assert_valid_svg,
    run_scifig_cli,
    sha256_file,
)

pytestmark = [pytest.mark.e2e, pytest.mark.tier4]


def _collect_finding_codes(audit_payload: dict[str, Any]) -> set[str]:
    codes: set[str] = set()
    for report in audit_payload.get("reports", []):
        for finding in report.get("findings", []):
            code = finding.get("code")
            if isinstance(code, str):
                codes.add(code)
    return codes


def _write_synthetic_r_svglite_panel(path: Path) -> Path:
    """Create a realistic synthetic R svglite panel requiring DOM sanitization on composition."""
    path.write_text(
        """<?xml version="1.0" encoding="UTF-8"?>
<svg xmlns="http://www.w3.org/2000/svg" class="svglite" width="440.00pt" height="165.00pt" viewBox="0 0 440.00 165.00">
  <defs>
    <style type="text/css">
      .svglite line, .svglite polyline, .svglite polygon, .svglite path, .svglite rect, .svglite circle {
        fill: none;
        stroke: #000000;
        stroke-linecap: round;
        stroke-linejoin: round;
        stroke-miterlimit: 10.00;
      }
      .svglite text {
        white-space: pre;
      }
    </style>
    <clipPath id="cp01">
      <rect x="44.00" y="14.00" width="380.00" height="114.00"/>
    </clipPath>
  </defs>
  <rect width="100%" height="100%" style="stroke: none; fill: #FFFFFF;"/>
  <g clip-path="url(#cp01)">
    <polyline points="62.00,112.00 156.00,88.00 250.00,60.00 344.00,38.00" style="stroke-width: 1.50; stroke: #0F4D92;"/>
    <circle cx="62.00" cy="112.00" r="3.0" style="fill: #0F4D92; stroke: #0F4D92;"/>
    <circle cx="156.00" cy="88.00" r="3.0" style="fill: #0F4D92; stroke: #0F4D92;"/>
    <circle cx="250.00" cy="60.00" r="3.0" style="fill: #0F4D92; stroke: #0F4D92;"/>
    <circle cx="344.00" cy="38.00" r="3.0" style="fill: #0F4D92; stroke: #0F4D92;"/>
  </g>
  <line x1="44.00" y1="128.00" x2="424.00" y2="128.00" style="stroke-width: 0.75; stroke: #CBD5E1;"/>
  <line x1="44.00" y1="14.00" x2="44.00" y2="128.00" style="stroke-width: 0.75; stroke: #CBD5E1;"/>
  <text x="234.00" y="152.00" text-anchor="middle" style="font-size: 7.50pt; font-family: 'Liberation Sans'; fill: #111827;">Follow-up cycle (weeks)</text>
  <text x="16.00" y="72.00" text-anchor="middle" transform="rotate(-90 16 72)" style="font-size: 7.50pt; font-family: 'Liberation Sans'; fill: #111827;">Response score (AU)</text>
</svg>
""",
        encoding="utf-8",
    )
    return path


def _write_synthetic_secondary_vector_panel(path: Path) -> Path:
    """Create a secondary vector schematic SVG with light-dark(), var(--...), opaque bg, and colliding id='cp01'."""
    path.write_text(
        """<?xml version="1.0" encoding="UTF-8"?>
<svg xmlns="http://www.w3.org/2000/svg" width="440.00pt" height="120.00pt" viewBox="0 0 440.00 120.00">
  <defs>
    <style type="text/css">
      .stage-line { stroke: var(--accent-track, #1F7A8C); stroke-width: 2; fill: none; }
      .stage-node { fill: #FFFFFF; stroke: light-dark(#1E293B, #E2E8F0); stroke-width: 1.2; }
    </style>
    <clipPath id="cp01">
      <rect x="0" y="0" width="440" height="120"/>
    </clipPath>
  </defs>
  <rect x="0" y="0" width="440" height="120" fill="#FFFFFF"/>
  <g clip-path="url(#cp01)">
    <line class="stage-line" x1="72" y1="62" x2="210" y2="62"/>
    <line class="stage-line" x1="210" y1="62" x2="348" y2="62"/>
    <circle class="stage-node" cx="72" cy="62" r="10"/>
    <circle class="stage-node" cx="210" cy="62" r="10"/>
    <circle class="stage-node" cx="348" cy="62" r="10"/>
    <text x="72" y="92" text-anchor="middle" font-family="Liberation Sans" font-size="8" style="fill: light-dark(#111827, #F8FAFC);">Intake (n = 180)</text>
    <text x="210" y="92" text-anchor="middle" font-family="Liberation Sans" font-size="8" style="fill: var(--ink-text, #111827);">Assay QC (n = 164)</text>
    <text x="348" y="92" text-anchor="middle" font-family="Liberation Sans" font-size="8" fill="#111827">Endpoint (n = 152)</text>
  </g>
</svg>
""",
        encoding="utf-8",
    )
    return path


# ---------------------------------------------------------------------------
# Test 1: Always-run deterministic E2E (zero R / zero optional rasterizers)
# ---------------------------------------------------------------------------


def test_scenario8_deterministic_synthetic_r_svglite_compose_audit_manifest_repro(
    tmp_path: Path,
) -> None:
    """Deterministic multi-panel R-svglite + vector composite -> defect fail -> compose clean -> manifest -> tamper fail."""
    from scifig.contract import new_contract, save_contract
    from scifig.manifest import validate_manifest

    panels_dir = tmp_path / "panels"
    panels_dir.mkdir()
    panel_a = _write_synthetic_r_svglite_panel(panels_dir / "panel_a_r_svglite.svg")
    panel_b = _write_synthetic_secondary_vector_panel(panels_dir / "panel_b_vector.svg")

    # 1. Defect gate: raw unsanitized composite with Wave 1 editorial & SVG defects MUST fail strict audit (exit 2)
    defect_plate = tmp_path / "defect_composite.svg"
    defect_plate.write_text(
        """<?xml version="1.0" encoding="UTF-8"?>
<svg xmlns="http://www.w3.org/2000/svg" width="170mm" height="125mm" viewBox="0 0 642.52 472.44">
  <style>
    .bad-css { stroke: light-dark(#0F4D92, #93C5FD); }
  </style>
  <rect x="0" y="0" width="642.52" height="472.44" fill="#FFFFFF"/>
  <text x="16" y="24" font-family="Liberation Sans" font-size="11" font-weight="bold" fill="#111827">A. Longitudinal Biomarker Trajectory</text>
  <line x1="16" y1="226" x2="626" y2="226" stroke="#CBD5E1" stroke-width="1"/>
  <svg x="24" y="34" width="580" height="180" viewBox="0 0 440 165">
    <defs><clipPath id="cp01"><rect x="0" y="0" width="440" height="165"/></clipPath></defs>
    <rect x="0" y="0" width="440" height="165" fill="#FFFFFF"/>
    <text x="220" y="90" text-anchor="middle" font-family="Liberation Sans" font-size="9" fill="#111827">Arm score</text>
  </svg>
  <svg x="24" y="244" width="580" height="180" viewBox="0 0 440 120">
    <defs><clipPath id="cp01"><rect x="0" y="0" width="440" height="120"/></clipPath></defs>
    <text x="220" y="70" text-anchor="middle" font-family="Liberation Sans" font-size="9" fill="#111827">Assay workflow</text>
  </svg>
</svg>
""",
        encoding="utf-8",
    )

    defect_res = run_scifig_cli(
        ["audit", str(defect_plate), "--editorial", "--check-parity", "--strict"],
        cwd=tmp_path,
    )
    assert defect_res.returncode == 2, (
        f"Expected exit 2 on defective composite, got {defect_res.returncode}.\n"
        f"stdout={defect_res.stdout!r}\nstderr={defect_res.stderr!r}"
    )
    defect_codes = _collect_finding_codes(defect_res.json_stdout())
    for required_code in (
        "panel_letter_with_title",
        "decorative_divider_line",
        "svg_unsupported_css",
        "nested_svg_opaque_bg_rect",
        "duplicate_svg_ids",
    ):
        assert required_code in defect_codes, (
            f"Expected defect code {required_code!r} in audit findings; got {sorted(defect_codes)}"
        )

    # 2. Clean pure-vector composition via subprocess CLI `scifig compose build`
    compose_spec: dict[str, Any] = {
        "schema_version": 1,
        "figure_id": "fig8_deterministic",
        "purpose": "manuscript",
        "domain_profile": "biomedical",
        "layout": {
            "mode": "vertical_stack",
            "width_mm": 170.0,
            "gap_mm": 6.0,
            "margin_mm": [3.0, 3.0, 3.0, 3.0],
            "background": "#FFFFFF",
        },
        "panels": [
            {
                "id": "r_trajectory",
                "label": "a",
                "backend": "r-svglite",
                "svg": "panels/panel_a_r_svglite.svg",
                "export_module": True,
                "module_name": "module_a_trajectory",
            },
            {
                "id": "assay_workflow",
                "label": "b",
                "backend": "raw-svg",
                "svg": "panels/panel_b_vector.svg",
                "export_module": True,
                "module_name": "module_b_workflow",
                "overlays": [
                    {
                        "icon": "dna_tube",
                        "size": 22.0,
                        "stroke": "#1E293B",
                        "accent": "#0F4D92",
                        "anchor": {"type": "absolute", "cx": 72.0, "cy": 28.0},
                    }
                ],
            },
        ],
        "export": {
            "formats": ["svg"],
            "dpi": 300,
            "export_modules": True,
            "strict_qc": True,
            "editorial_qc": True,
            "check_parity": True,
        },
    }
    compose_yaml = tmp_path / "compose.yaml"
    compose_yaml.write_text(yaml.safe_dump(compose_spec, sort_keys=False), encoding="utf-8")

    out_dir = tmp_path / "out_deterministic"
    compose_res = run_scifig_cli(
        [
            "compose",
            "build",
            str(compose_yaml),
            "--out-dir",
            str(out_dir),
            "--format",
            "svg",
            "--editorial-qc",
            "--check-parity",
            "--strict-qc",
        ],
        cwd=tmp_path,
    )
    compose_payload = compose_res.assert_ok()
    assert compose_payload["figure_id"] == "fig8_deterministic"
    assert compose_payload["qc_findings_count"] == 0

    comp_svg = Path(compose_payload["composite"]["svg"])
    geom_json = Path(compose_payload["geometry_manifest"])
    mod_a_svg = Path(compose_payload["modules"]["r_trajectory"]["svg"])
    mod_b_svg = Path(compose_payload["modules"]["assay_workflow"]["svg"])
    for svg_file in (comp_svg, mod_a_svg, mod_b_svg):
        assert_valid_svg(svg_file)
    assert geom_json.is_file()

    # Verify SVG DOM sanitization guarantees directly on the composed SVG
    comp_text = comp_svg.read_text(encoding="utf-8")
    assert "light-dark(" not in comp_text
    assert "var(--" not in comp_text
    assert 'id="cp01"' not in comp_text  # namespaced into per-panel prefixes
    root = ET.fromstring(comp_text)
    all_ids = [el.attrib["id"] for el in root.iter() if el.attrib.get("id")]
    assert len(all_ids) == len(set(all_ids)), f"Duplicate IDs remained after compose: {all_ids}"
    polylines = [el for el in root.iter() if el.tag.endswith("polyline")]
    assert polylines, "Expected <polyline> artist from synthetic R svglite panel"
    assert all("fill" in (pl.attrib.get("style") or "") or "fill" in pl.attrib for pl in polylines)

    # 3. Strict CLI audit on composed plate + geometry manifest -> exit 0, 0 findings
    audit_res = run_scifig_cli(
        [
            "audit",
            str(comp_svg),
            "--geometry",
            str(geom_json),
            "--editorial",
            "--check-parity",
            "--strict",
        ],
        cwd=tmp_path,
    )
    audit_payload = audit_res.assert_ok()
    assert audit_payload["summary"]["error"] == 0
    assert audit_payload["summary"]["warning"] == 0
    assert _collect_finding_codes(audit_payload) == set()

    # 4. Provenance lock via `scifig manifest` + `scifig repro-check` (intact = 0, tampered = 2)
    contract = new_contract(
        "fig8_deterministic",
        purpose="manuscript",
        claim="Longitudinal biomarker trajectory aligns with cohort assay attrition stages.",
        outputs=("svg",),
        figure_type="hybrid-svg-multipanel",
        qc_level="review",
    )
    contract["renderer"]["selected"] = "svg-compose"
    contract["renderer"]["selection_reason"] = "Pure-vector multi-backend SVG plate composition"
    contract_path = save_contract(contract, tmp_path / "contract.yaml")
    manifest_path = tmp_path / "manifest.json"

    man_res = run_scifig_cli(
        [
            "manifest",
            str(contract_path),
            "--renderer",
            "svg-compose",
            "--project-root",
            str(tmp_path),
            "--input",
            str(compose_yaml),
            "--input",
            str(panel_a),
            "--input",
            str(panel_b),
            "--output",
            str(comp_svg),
            "--output",
            str(geom_json),
            "--write",
            str(manifest_path),
        ],
        cwd=tmp_path,
    )
    man_res.assert_ok()
    assert manifest_path.is_file()
    manifest_data = json.loads(manifest_path.read_text(encoding="utf-8"))
    validate_manifest(manifest_data)

    output_hashes = {Path(rec["path"]).name: rec["sha256"] for rec in manifest_data["files"]["outputs"]}
    assert output_hashes[comp_svg.name] == sha256_file(comp_svg)
    assert output_hashes[geom_json.name] == sha256_file(geom_json)

    repro_ok = run_scifig_cli(
        ["repro-check", str(manifest_path), "--project-root", str(tmp_path)],
        cwd=tmp_path,
    )
    repro_ok_payload = repro_ok.assert_ok()
    assert repro_ok_payload["ok"] is True
    assert repro_ok_payload["reasons"] == []

    # Tamper with composite SVG -> `scifig repro-check` MUST fail with exit code 2
    comp_svg.write_text(comp_text + "\n<!-- tampered-after-manifest -->\n", encoding="utf-8")
    repro_tamper = run_scifig_cli(
        ["repro-check", str(manifest_path), "--project-root", str(tmp_path)],
        cwd=tmp_path,
    )
    assert repro_tamper.returncode == 2
    tamper_payload = repro_tamper.json_stdout()
    assert tamper_payload["ok"] is False
    assert tamper_payload["reasons"], "Expected non-empty tamper reasons from repro-check"


# ---------------------------------------------------------------------------
# Test 2: Live R + svglite + patchwork + ggalluvial + CairoSVG + resvg_py E2E
# ---------------------------------------------------------------------------


@pytest.mark.requires_r("ggplot2", "svglite", "patchwork", "ggalluvial", "jsonlite")
@pytest.mark.requires_svg_render
@pytest.mark.requires_qc
def test_scenario8_live_r_svglite_alluvial_vector_composite_parity_and_manifest(
    tmp_path: Path,
) -> None:
    """Live Rscript + scifig_theme.R + tokens.json -> compose build (SVG/PDF/300-DPI PNG) -> 0-finding audit -> manifest --include-r."""
    from scifig.contract import new_contract, save_contract
    from scifig.manifest import validate_manifest
    from scifig.r import run_r_script, write_r_context
    from scifig.tokens import resolve_style_tokens

    # 1. Resolve StyleTokens & materialize tokens.json + packaged scifig_theme.R
    tokens = resolve_style_tokens(
        purpose="manuscript",
        domain_profile="biomedical",
        width_mm=170.0,
        height_mm=125.0,
        transparent=True,
    )
    r_ctx = write_r_context(tokens, tmp_path / "r_ctx")
    tokens_json = Path(r_ctx["tokens_path"])
    assert tokens_json.is_file()

    panels_dir = tmp_path / "panels"
    panels_dir.mkdir()
    panel_a_svg = panels_dir / "panel_a_alluvial.svg"
    panel_b_svg = panels_dir / "panel_b_patchwork.svg"

    # 2. Execute real Rscript using packaged scifig_theme.R + StyleTokens JSON
    r_script = tmp_path / "render_clinical_panels.R"
    r_script.write_text(
        f"""
suppressPackageStartupMessages({{
  library(ggplot2)
  library(ggalluvial)
  library(patchwork)
}})

source(Sys.getenv("SCIFIG_THEME_R"))
tok <- scifig_load_tokens()
stopifnot(is.list(tok), !is.null(tok$colors$semantic$primary))

pal_primary <- scifig_color("primary", tok)
pal_secondary <- scifig_color("secondary", tok)
pal_accent <- scifig_color("accent", tok)
ink <- scifig_color("ink", tok)
slate_mid <- scifig_color("slate_mid", tok)

# Panel A: Mass-conserving clinical cohort stratification alluvial flow (ggalluvial)
cohort_df <- data.frame(
  Stage = factor(
    c("Screened", "Screened", "Screened", "Screened"),
    levels = c("Screened")
  ),
  Arm = factor(
    c("Control", "Control", "Treated", "Treated"),
    levels = c("Control", "Treated")
  ),
  Outcome = factor(
    c("Responder", "Non-responder", "Responder", "Non-responder"),
    levels = c("Responder", "Non-responder")
  ),
  Freq = c(28L, 62L, 64L, 26L)
)
stopifnot(sum(cohort_df$Freq) == 180L)

p_alluvial <- ggplot(
  cohort_df,
  aes(axis1 = Arm, axis2 = Outcome, y = Freq)
) +
  geom_alluvium(aes(fill = Arm), width = 0.24, alpha = 0.72, knot.pos = 0.4) +
  geom_stratum(width = 0.24, fill = "#FFFFFF", color = slate_mid, linewidth = scifig_lwd(0.6)) +
  geom_text(
    stat = "stratum",
    aes(label = after_stat(stratum)),
    family = scifig_font_family(tok),
    size = scifig_pt(7.2),
    color = ink
  ) +
  scale_x_discrete(
    limits = c("Treatment arm", "Clinical response"),
    expand = c(0.14, 0.08)
  ) +
  scale_fill_manual(values = c("Control" = pal_primary, "Treated" = pal_secondary)) +
  labs(x = NULL, y = "Patients (n)") +
  theme_scifig(tok, grid = "none", open_axes = TRUE) +
  theme(
    legend.position = "none",
    plot.margin = margin(6, 10, 6, 8)
  )

scifig_save_svg(
  p_alluvial,
  {json.dumps(str(panel_a_svg))},
  width_mm = 158,
  height_mm = 58,
  tokens = tok,
  bg = "transparent"
)

# Panel B: 2-subpanel clinical biomarker & subgroup effect patchwork composite
set.seed(42)
bio_df <- data.frame(
  Arm = factor(rep(c("Control", "Treated"), each = 18L), levels = c("Control", "Treated")),
  Score = c(rnorm(18L, mean = 4.1, sd = 0.7), rnorm(18L, mean = 6.8, sd = 0.8))
)

p_b1 <- ggplot(bio_df, aes(x = Arm, y = Score, fill = Arm)) +
  geom_boxplot(width = 0.46, alpha = 0.35, color = ink, outlier.shape = NA, linewidth = scifig_lwd(0.6)) +
  geom_point(
    aes(color = Arm),
    position = position_jitter(width = 0.10, seed = 42),
    size = 1.6,
    alpha = 0.85
  ) +
  scale_fill_manual(values = c("Control" = pal_primary, "Treated" = pal_secondary)) +
  scale_color_manual(values = c("Control" = pal_primary, "Treated" = pal_secondary)) +
  labs(x = "Cohort arm", y = "Biomarker score (AU)") +
  theme_scifig(tok, grid = "none", open_axes = TRUE) +
  theme(legend.position = "none", plot.margin = margin(6, 12, 6, 6))

sub_df <- data.frame(
  Subgroup = factor(c("Stage II", "Stage III", "Stage IV"), levels = c("Stage IV", "Stage III", "Stage II")),
  Delta = c(2.1, 2.8, 2.5),
  Lo = c(1.3, 2.0, 1.6),
  Hi = c(2.9, 3.6, 3.4)
)

p_b2 <- ggplot(sub_df, aes(x = Delta, y = Subgroup)) +
  geom_vline(xintercept = 0, linetype = "dashed", color = slate_mid, linewidth = scifig_lwd(0.5)) +
  geom_errorbar(
    aes(xmin = Lo, xmax = Hi),
    orientation = "y",
    width = 0.18,
    color = pal_accent,
    linewidth = scifig_lwd(0.85)
  ) +
  geom_point(size = 2.4, color = pal_accent) +
  scale_x_continuous(limits = c(-0.2, 4.0), breaks = c(0, 1, 2, 3, 4)) +
  labs(x = "Mean delta (95% CI)", y = NULL) +
  theme_scifig(tok, grid = "none", open_axes = TRUE) +
  theme(plot.margin = margin(6, 8, 6, 12))

p_patchwork <- (p_b1 | p_b2) +
  plot_layout(widths = c(1.05, 1.0)) +
  plot_annotation(theme = theme_scifig_void(tok))

scifig_save_svg(
  p_patchwork,
  {json.dumps(str(panel_b_svg))},
  width_mm = 158,
  height_mm = 58,
  tokens = tok,
  bg = "transparent"
)
""",
        encoding="utf-8",
    )

    r_run = run_r_script(
        r_script,
        tokens_path=tokens_json,
        cwd=tmp_path,
        forbid_rplots_pdf=True,
    )
    assert r_run.ok is True
    assert not (tmp_path / "Rplots.pdf").exists()
    assert_valid_svg(panel_a_svg)
    assert_valid_svg(panel_b_svg)

    # 3. Compose pure-vector multi-format plate via subprocess CLI `scifig compose build`
    compose_spec: dict[str, Any] = {
        "schema_version": 1,
        "figure_id": "fig8_live_r_plate",
        "purpose": "manuscript",
        "domain_profile": "biomedical",
        "layout": {
            "mode": "vertical_stack",
            "width_mm": 170.0,
            "gap_mm": 6.0,
            "margin_mm": [3.0, 3.0, 3.0, 3.0],
            "background": "#FFFFFF",
        },
        "panels": [
            {
                "id": "cohort_alluvial",
                "label": "a",
                "backend": "r-svglite",
                "svg": "panels/panel_a_alluvial.svg",
                "export_module": True,
                "module_name": "panel_a_alluvial",
            },
            {
                "id": "biomarker_patchwork",
                "label": "b",
                "backend": "r-svglite",
                "svg": "panels/panel_b_patchwork.svg",
                "export_module": True,
                "module_name": "panel_b_patchwork",
            },
        ],
        "export": {
            "formats": ["svg", "pdf", "png"],
            "dpi": 300,
            "export_modules": True,
            "strict_qc": True,
            "editorial_qc": True,
            "check_parity": True,
        },
    }
    compose_yaml = tmp_path / "compose_live.yaml"
    compose_yaml.write_text(yaml.safe_dump(compose_spec, sort_keys=False), encoding="utf-8")

    out_dir = tmp_path / "out_live"
    compose_res = run_scifig_cli(
        [
            "compose",
            "build",
            str(compose_yaml),
            "--out-dir",
            str(out_dir),
            "--dpi",
            "300",
            "--editorial-qc",
            "--check-parity",
            "--strict-qc",
        ],
        cwd=tmp_path,
    )
    compose_payload = compose_res.assert_ok()
    assert compose_payload["qc_findings_count"] == 0, json.dumps(compose_payload, indent=2)

    comp = compose_payload["composite"]
    assert comp["pdf_backend"] == "cairosvg"
    assert comp["png_backend"] == "resvg_py"

    comp_svg = Path(comp["svg"])
    comp_pdf = Path(comp["pdf"])
    comp_png = Path(comp["png"])
    geom_json = Path(compose_payload["geometry_manifest"])

    assert_valid_svg(comp_svg)
    assert_valid_pdf(comp_pdf)
    assert_valid_png(comp_png, expected_dpi=300)
    assert geom_json.is_file()

    # Verify standalone constitutive modules were exported in all 3 formats
    for mod_key in ("cohort_alluvial", "biomarker_patchwork"):
        mod = compose_payload["modules"][mod_key]
        assert_valid_svg(Path(mod["svg"]))
        assert_valid_pdf(Path(mod["pdf"]))
        assert_valid_png(Path(mod["png"]), expected_dpi=300)

    # 4. Independent strict subprocess CLI audit across SVG + PDF + 300-DPI PNG + geometry -> 0 findings!
    audit_res = run_scifig_cli(
        [
            "audit",
            str(comp_svg),
            str(comp_pdf),
            str(comp_png),
            "--geometry",
            str(geom_json),
            "--editorial",
            "--check-parity",
            "--min-dpi",
            "300",
            "--strict",
        ],
        cwd=tmp_path,
    )
    audit_payload = audit_res.assert_ok()
    assert audit_payload["summary"]["error"] == 0, json.dumps(audit_payload, indent=2)
    assert audit_payload["summary"]["warning"] == 0, json.dumps(audit_payload, indent=2)
    assert _collect_finding_codes(audit_payload) == set()
    parity = audit_payload["parity"]
    assert parity["text_recall"] is not None and parity["text_recall"] >= 0.90
    assert parity["pixel_mae"] is not None and parity["pixel_mae"] <= 6.0

    # 5. Subprocess CLI `scifig manifest --include-r` locks R version + package versions + SHA-256 hashes
    contract = new_contract(
        "fig8_live_r_plate",
        purpose="manuscript",
        claim="Treatment shifts clinical cohort response and elevates biomarker scores across disease stages.",
        outputs=("svg", "pdf", "png"),
        figure_type="hybrid-svg-multipanel",
        qc_level="review",
    )
    contract["renderer"]["selected"] = "svg-compose"
    contract["renderer"]["selection_reason"] = "R svglite ggalluvial + patchwork pure-vector composition"
    contract_path = save_contract(contract, tmp_path / "contract_live.yaml")
    manifest_path = tmp_path / "manifest_live.json"

    man_res = run_scifig_cli(
        [
            "manifest",
            str(contract_path),
            "--renderer",
            "svg-compose",
            "--include-r",
            "--project-root",
            str(tmp_path),
            "--code",
            str(r_script),
            "--input",
            str(compose_yaml),
            "--input",
            str(tokens_json),
            "--output",
            str(comp_svg),
            "--output",
            str(comp_pdf),
            "--output",
            str(comp_png),
            "--output",
            str(geom_json),
            "--write",
            str(manifest_path),
        ],
        cwd=tmp_path,
    )
    man_res.assert_ok()
    manifest_data = json.loads(manifest_path.read_text(encoding="utf-8"))
    validate_manifest(manifest_data)

    r_env = manifest_data["environment"]["r_environment"]
    assert r_env["available"] is True
    assert isinstance(r_env["r_version"], str) and r_env["r_version"]
    assert len(r_env["snapshot_sha256"]) == 64
    for pkg_name in ("ggplot2", "svglite", "patchwork", "ggalluvial"):
        assert r_env["packages"].get(pkg_name), f"R package {pkg_name!r} version missing in manifest"

    out_hashes = {Path(rec["path"]).name: rec["sha256"] for rec in manifest_data["files"]["outputs"]}
    for out_file in (comp_svg, comp_pdf, comp_png, geom_json):
        assert out_hashes[out_file.name] == sha256_file(out_file)

    repro_res = run_scifig_cli(
        ["repro-check", str(manifest_path), "--project-root", str(tmp_path)],
        cwd=tmp_path,
    )
    repro_payload = repro_res.assert_ok()
    assert repro_payload["ok"] is True
    assert repro_payload["reasons"] == []
