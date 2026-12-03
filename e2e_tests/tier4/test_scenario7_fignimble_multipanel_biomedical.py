"""Tier 4 Scenario 7 — Fignimble Multi-Panel Composition Across Experimental, Clinical & Genomics Domains.

4-panel composite biomedical manuscript Figure 1 (`180 mm x 140 mm`):
- Panel A: Experimental biology SuperPlot + real CLI `stats.json` brackets
- Panel B: Multi-axes Oncology Kaplan-Meier + 95% CI + aligned risk table + explicit log-rank p
- Panel C: Multi-axes Gardner-Altman Estimation Plot (raw + effect-size 95% CI)
- Panel D: Genomics DESeq2 Volcano Plot (`NA` excluded, `padj==0` capped)

Tests:
1. Unconditional Test 1: Generate real CLI `stats.json` files, author standalone `panel_a.py`..
   `panel_d.py` with `def draw(fig):`, invoke each inside `assert_no_plt_figure_calls()` +
   `assert_no_stray_figures()` under `domain_profile: "biomedical"`, verify Panel A bracket
   non-overlap & headroom, Panels B & C `SubGridSpec` multi-axes subdivision, Panel D NA/zero-padj
   hygiene, and clean `audit_pdf` / `audit_svg` on all 4 panels.
2. Unconditional Test 2: Author `fig1.py` (`180 mm x 140 mm`), run `scifig render` plan mode with
   `domain_profile: "biomedical"`, `journal: "npj Genomic Medicine"`, verified `journal_profile`,
   and frozen `paper_palette` -> inspect `fignimble-run.json` propagation and verify `fig1.py` is
   unmutated.
3. Conditional Native Test 3 (`@pytest.mark.requires_fignimble` + `pytest.importorskip("fignimble")`):
   execute `scifig render --execute`, audit composite PDF (`180 mm ± 1 mm`, verified min font,
   zero `replacement_glyph`/`text_outside_page`), `scifig manifest --fignimble-report ... --stats ...`,
   and `scifig repro-check` exit `0`.
"""

from __future__ import annotations

import importlib.util
import json
import re
from pathlib import Path
from typing import Any

import pytest

from e2e_tests.fixtures_data import ORACLE_O2_INDEPENDENT, write_json
from e2e_tests.helpers import (
    assert_no_bracket_overlap,
    assert_no_plt_figure_calls,
    assert_no_stray_figures,
    assert_qc_clean,
    assert_valid_pdf,
    assert_valid_svg,
    assert_y_headroom_contains_brackets,
    extract_axes_texts,
    first_not_none,
    resolve_cli_flag,
    resolve_optional_cli_flag,
    resolve_stats_method,
    run_scifig_cli,
    sha256_file,
    validate_stats_json_payload,
)

pytestmark = [pytest.mark.e2e, pytest.mark.tier4]


def _setup_four_panel_workspace(
    superplot_data: dict[str, Any],
    oncology_rct_cohort: dict[str, Any],
    genomics_de_tables: dict[str, Any],
    tmp_path: Path,
    *,
    generate_cli_stats: bool = True,
) -> dict[str, Any]:
    """Generate real CLI stats.json files, 4 `def draw(fig):` panels, fig1.py, profile, palette, contract, render spec."""
    import yaml

    from scifig.contract import new_contract, save_contract
    from scifig.palette import canonical_palette_sha256
    from scifig.render_spec import save_render_spec

    stats_a_path = tmp_path / "stats_a.json"
    stats_b_path = tmp_path / "stats_b.json"

    if generate_cli_stats:
        # 1. Real CLI stats_a.json (SuperPlot biological-replicate ANOVA + Tukey)
        grp_flag = resolve_cli_flag(["stats", "compare"], ["--group", "--group-col"], cwd=tmp_path)
        val_flag = resolve_cli_flag(["stats", "compare"], ["--value", "--value-col"], cwd=tmp_path)
        meth_c_flag = resolve_cli_flag(["stats", "compare"], ["--method", "--test"], cwd=tmp_path)
        ph_flag = resolve_cli_flag(["stats", "compare"], ["--posthoc", "--post-hoc"], cwd=tmp_path)
        out_c_flag = resolve_cli_flag(["stats", "compare"], ["--out", "--output"], cwd=tmp_path)
        rep_flag = resolve_optional_cli_flag(
            ["stats", "compare"],
            ["--replicate", "--replicate-col", "--bio-replicate", "--unit-col"],
            cwd=tmp_path,
        )
        m_anova = resolve_stats_method("compare", ["anova", "oneway_anova", "one-way-anova"], cwd=tmp_path)
        m_tukey = resolve_stats_method("compare", ["tukey", "tukey_hsd", "tukey-hsd"], cwd=tmp_path)

        if rep_flag is not None:
            cmd_a = [
                "stats", "compare", str(superplot_data["tsv"]),
                grp_flag, "group", val_flag, "value", rep_flag, "replicate",
                meth_c_flag, m_anova, ph_flag, m_tukey, out_c_flag, str(stats_a_path),
            ]
        else:
            cmd_a = [
                "stats", "compare", str(superplot_data["bio_means_tsv"]),
                grp_flag, "group", val_flag, "value",
                meth_c_flag, m_anova, ph_flag, m_tukey, out_c_flag, str(stats_a_path),
            ]
        stats_a = run_scifig_cli(cmd_a, cwd=tmp_path).assert_ok()
        validate_stats_json_payload(stats_a)

        # 2. Real CLI stats_b.json (Oncology RCT KM + log-rank)
        dur_flag = resolve_cli_flag(["stats", "survival"], ["--duration", "--time", "--duration-col"], cwd=tmp_path)
        evt_flag = resolve_cli_flag(["stats", "survival"], ["--event", "--status", "--event-col"], cwd=tmp_path)
        sgrp_flag = resolve_cli_flag(["stats", "survival"], ["--group", "--group-col"], cwd=tmp_path)
        smeth_flag = resolve_cli_flag(["stats", "survival"], ["--method", "--test"], cwd=tmp_path)
        sout_flag = resolve_cli_flag(["stats", "survival"], ["--out", "--output"], cwd=tmp_path)
        m_km = resolve_stats_method("survival", ["km-logrank", "km_logrank", "km", "kaplan-meier"], cwd=tmp_path)

        stats_b = run_scifig_cli(
            [
                "stats", "survival", str(oncology_rct_cohort["survival_tsv"]),
                dur_flag, "duration", evt_flag, "event", sgrp_flag, "arm",
                smeth_flag, m_km, sout_flag, str(stats_b_path),
            ],
            cwd=tmp_path,
        ).assert_ok()
        validate_stats_json_payload(stats_b)

    # 3. Write 4 clean standalone Fignimble panel scripts exposing `def draw(fig):`
    panels_dir = tmp_path / "panels"
    panels_dir.mkdir(parents=True, exist_ok=True)

    panel_a_py = panels_dir / "panel_a.py"
    panel_a_py.write_text(
        f"""from __future__ import annotations
import csv
import json
from pathlib import Path
from scifig.plots import add_stat_brackets, make_superplot

DATA_PATH = Path({str(superplot_data["tsv"])!r})
STATS_PATH = Path({str(stats_a_path)!r})

def draw(fig):
    with DATA_PATH.open("r", encoding="utf-8", newline="") as fh:
        rows = [
            {{"group": r["group"], "replicate": r["replicate"], "value": float(r["value"])}}
            for r in csv.DictReader(fh, delimiter="\\t")
        ]
    stats_payload = json.loads(STATS_PATH.read_text(encoding="utf-8"))
    ax = fig.add_subplot(1, 1, 1)
    make_superplot(ax, rows, seed=42)
    add_stat_brackets(ax, stats_payload, style="explicit_p", domain_context="experimental", use_adjusted=True)
    ax.set_ylabel("Fluorescence (a.u.)")
    return ax
""",
        encoding="utf-8",
    )

    panel_b_py = panels_dir / "panel_b.py"
    panel_b_py.write_text(
        f"""from __future__ import annotations
import json
from pathlib import Path
from scifig.plots import make_kaplan_meier

STATS_PATH = Path({str(stats_b_path)!r})

def draw(fig):
    km_stats = json.loads(STATS_PATH.read_text(encoding="utf-8"))
    ax_placeholder = fig.add_subplot(1, 1, 1)
    return make_kaplan_meier(
        ax_placeholder,
        km_stats,
        show_ci=True,
        show_risk_table=True,
        show_censoring=True,
    )
""",
        encoding="utf-8",
    )

    o2_data = {"Control": ORACLE_O2_INDEPENDENT["group_a"], "Treated": ORACLE_O2_INDEPENDENT["group_b"]}
    panel_c_py = panels_dir / "panel_c.py"
    panel_c_py.write_text(
        f"""from __future__ import annotations
from scifig.plots import make_estimation_plot

DATA = {o2_data!r}

def draw(fig):
    ax_placeholder = fig.add_subplot(1, 1, 1)
    return make_estimation_plot(ax_placeholder, DATA, seed=42)
""",
        encoding="utf-8",
    )

    panel_d_py = panels_dir / "panel_d.py"
    panel_d_py.write_text(
        f"""from __future__ import annotations
import csv
from pathlib import Path
from scifig.plots import make_volcano_plot

DATA_PATH = Path({str(genomics_de_tables["deseq2_tsv"])!r})

def draw(fig):
    rows = []
    with DATA_PATH.open("r", encoding="utf-8", newline="") as fh:
        for r in csv.DictReader(fh, delimiter="\\t"):
            padj = None if r["padj"] in ("", "NA", "NaN", "None") else float(r["padj"])
            rows.append({{
                "gene": r["gene"],
                "log2FoldChange": float(r["log2FoldChange"]),
                "padj": padj,
                "baseMean": float(r["baseMean"]),
            }})
    ax = fig.add_subplot(1, 1, 1)
    return make_volcano_plot(ax, rows, preset="deseq2", top_n=5)
""",
        encoding="utf-8",
    )

    # 4. Native Fignimble fig1.py (180 mm x 140 mm double-column layout)
    fig1_py = tmp_path / "fig1.py"
    fig1_py.write_text(
        f"""from fignimble import Figure, Style

fig = Figure(width=180, height=140, style=Style(font="DejaVu Sans", size=8))
fig.panel({str(panel_a_py)!r}, x=6, y=6, w=80, h=60)
fig.panel({str(panel_b_py)!r}, x=94, y=6, w=80, h=60)
fig.panel({str(panel_c_py)!r}, x=6, y=74, w=80, h=60)
fig.panel({str(panel_d_py)!r}, x=94, y=74, w=80, h=60)
""",
        encoding="utf-8",
    )

    # 5. Verified journal profile JSON & frozen paper palette YAML
    journal_profile_path = write_json(
        tmp_path / "journal_profile.json",
        {
            "schema_version": 1,
            "journal": "npj Genomic Medicine",
            "status": "verified",
            "accessed_at": "2026-12-03",
            "sources": ["https://www.nature.com/npjgenmed/authors-and-referees"],
            "requirements": {
                "width_mm": 180,
                "widths": {"double_column_mm": 180},
                "font": "DejaVu Sans",
                "font_size": 8,
                "min_font": 6,
                "linewidth": 0.9,
            },
        },
    )
    palette_payload = {
        "schema_version": 1,
        "palette_id": "biomed_paper_palette_v1",
        "paper_id": "biomed_study_2026",
        "status": "frozen",
        "semantic": {
            "primary": "#1B4F72",
            "secondary": "#B03A2E",
            "accent": "#117A65",
            "neutral": "#566573",
        },
    }
    palette_path = tmp_path / "paper_palette.yaml"
    palette_path.write_text(yaml.safe_dump(palette_payload, sort_keys=False), encoding="utf-8")
    palette_sha = canonical_palette_sha256(palette_payload)

    # 6. Figure Contract & Render Spec
    contract = new_contract(
        "fig1_biomedical_multipanel",
        purpose="manuscript",
        claim="Integrated experimental, survival, effect-size, and transcriptomic evidence supports treatment efficacy.",
    )
    contract["claim"]["results_question"] = (
        "How do cellular, survival, effect-size, and differential-expression endpoints align?"
    )
    contract["target"] = {
        "journal": "npj Genomic Medicine",
        "journal_profile_status": "verified",
        "width_mm": 180,
        "height_mm": 140,
        "aspect_ratio": None,
    }
    contract["panels"] = [
        {"id": "A", "role": "primary", "purpose": "SuperPlot biological-replicate fluorescence", "renderer": "matplotlib"},
        {"id": "B", "role": "primary", "purpose": "Overall survival KM with risk table", "renderer": "matplotlib"},
        {"id": "C", "role": "validation", "purpose": "Gardner-Altman effect size CI", "renderer": "matplotlib"},
        {"id": "D", "role": "decomposition", "purpose": "DESeq2 differential expression volcano", "renderer": "matplotlib"},
    ]
    contract["renderer"] = {
        "figure_type": "multipanel",
        "preferred": "fignimble",
        "selected": "fignimble",
        "selection_reason": "4-panel mixed-domain manuscript composition",
    }
    contract["style"]["domain_profile"] = "biomedical"
    contract["style"]["journal_profile"] = str(journal_profile_path)
    contract["style"]["paper_palette"] = str(palette_path)
    contract["style"]["paper_palette_id"] = "biomed_paper_palette_v1"
    contract["style"]["paper_palette_sha256"] = palette_sha
    contract["accessibility"] = {
        "color_only_encoding": False,
        "redundant_encodings": ["position", "marker", "direct_label", "risk_table"],
    }
    stats_meta: dict[str, Any] = {
        "experimental_unit": "biological_replicate",
        "paired": False,
        "replicate_structure": "biological_and_technical",
        "error_bar_type": "SD",
        "tests_declared": ["anova", "tukey", "logrank"],
        "multiple_testing_correction": "tukey",
        "annotation_style": "explicit_p",
        "domain_context": "experimental",
        "normality_gate_used": False,
        "evaluable_denominator_note": "Panel A n=4 bio reps/group; Panel B N=120 RCT patients; Panel D 385/400 evaluable genes.",
        "missing_data_handling": "15 NA DESeq2 genes excluded and reported; 3 padj==0 genes capped.",
        "alpha": 0.05,
    }
    if generate_cli_stats:
        stats_meta["stats_file"] = stats_a_path.name
        stats_meta["stats_sha256"] = sha256_file(stats_a_path)
    contract["statistics"] = stats_meta
    contract_path = save_contract(contract, tmp_path / "contract.yaml")

    out_pdf = tmp_path / "fig1.pdf"
    render_spec_path = save_render_spec(
        {
            "schema_version": 1,
            "renderer_id": "fignimble",
            "figure_type": "multipanel",
            "inputs": {"figure": str(fig1_py)},
            "output": {"path": str(out_pdf), "dpi": 300},
            "options": {
                "journal": "npj Genomic Medicine",
                "journal_profile": str(journal_profile_path),
                "palette_path": str(palette_path),
                "domain_profile": "biomedical",
            },
        },
        tmp_path / "render.yaml",
    )

    return {
        "stats_a_path": stats_a_path,
        "stats_b_path": stats_b_path,
        "panel_scripts": {
            "A": panel_a_py,
            "B": panel_b_py,
            "C": panel_c_py,
            "D": panel_d_py,
        },
        "fig1_py": fig1_py,
        "journal_profile_path": journal_profile_path,
        "palette_path": palette_path,
        "palette_sha": palette_sha,
        "contract_path": contract_path,
        "render_spec_path": render_spec_path,
        "out_pdf": out_pdf,
    }


def _load_module_from_path(name: str, path: Path) -> Any:
    spec = importlib.util.spec_from_file_location(name, str(path))
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_scenario7_four_panel_draw_fig_invariance_and_qc(
    superplot_data: dict[str, Any],
    oncology_rct_cohort: dict[str, Any],
    genomics_de_tables: dict[str, Any],
    tmp_path: Path,
) -> None:
    """Scenario 7 (Unconditional 1): All 4 `def draw(fig):` panels pass figure-count safety, SubGridSpec & QC."""
    import matplotlib.pyplot as plt
    import numpy as np

    from scifig.style import FigureStyle, apply_publication_style

    ws = _setup_four_panel_workspace(superplot_data, oncology_rct_cohort, genomics_de_tables, tmp_path)

    for panel_id, script_path in ws["panel_scripts"].items():
        mod = _load_module_from_path(f"scifig_t4_panel_{panel_id}", script_path)
        assert callable(getattr(mod, "draw", None)), f"{script_path} must expose def draw(fig):"

        apply_publication_style(FigureStyle(font_size=8.0), domain_profile="biomedical")
        fig = plt.figure(figsize=(4.4, 3.6))
        with assert_no_plt_figure_calls():
            ret = assert_no_stray_figures(mod.draw, fig)

        if panel_id == "A":
            assert len(fig.axes) >= 1
            ax_a = fig.axes[0]
            total_pts = sum(len(c.get_offsets()) for c in ax_a.collections if hasattr(c, "get_offsets"))
            assert total_pts >= 180
            assert_no_bracket_overlap(ax_a, min_brackets=1)
            assert_y_headroom_contains_brackets(ax_a)
        elif panel_id == "B":
            # Multi-axes KM + aligned risk table subdivided via SubGridSpec without plt.figure()
            assert len(fig.axes) >= 2, f"Panel B KM+risk must subdivide into >=2 axes, got {len(fig.axes)}"
            all_b_texts = " | ".join(t for ax in fig.axes for t in extract_axes_texts(ax))
            assert re.search(r"p\s*(?:=|<|≤)", all_b_texts, flags=re.IGNORECASE), (
                f"Panel B KM missing mandatory explicit log-rank p-value: {all_b_texts!r}"
            )
            assert "*" not in all_b_texts
            assert "60" in all_b_texts
        elif panel_id == "C":
            # Multi-axes Gardner-Altman Estimation Plot subdivided via SubGridSpec without plt.figure()
            assert len(fig.axes) >= 2, f"Panel C Estimation Plot must subdivide into >=2 axes, got {len(fig.axes)}"
        elif panel_id == "D":
            # DESeq2 Volcano NA & padj==0 hygiene
            ax_d = fig.axes[0]
            colls = [c for c in ax_d.collections if hasattr(c, "get_offsets") and len(c.get_offsets()) > 0]
            assert colls
            offs = np.vstack([c.get_offsets() for c in colls])
            assert len(offs) == 385, f"Panel D Volcano must plot 385 evaluable genes (15 NA excluded), got {len(offs)}"
            assert np.all(np.isfinite(offs)), "Panel D Volcano has non-finite coordinates!"
            assert isinstance(ret, dict), (
                f"Panel D make_volcano_plot draw(fig) must return metadata dict, got {type(ret)}"
            )
            assert int(ret["evaluable_n"]) == 385
            assert int(ret["na_excluded_n"]) == 15
            assert int(ret["zero_padj_capped_n"]) == 3

        fig.tight_layout()
        p_pdf = tmp_path / f"panel_{panel_id}.pdf"
        p_svg = tmp_path / f"panel_{panel_id}.svg"
        fig.savefig(p_pdf)
        fig.savefig(p_svg)
        assert_valid_pdf(p_pdf)
        assert_valid_svg(p_svg)
        assert_qc_clean(p_pdf, allow_warnings=True)
        assert_qc_clean(p_svg, allow_warnings=True)


def test_scenario7_fignimble_plan_precedence_no_source_mutation(
    superplot_data: dict[str, Any],
    oncology_rct_cohort: dict[str, Any],
    genomics_de_tables: dict[str, Any],
    tmp_path: Path,
) -> None:
    """Scenario 7 (Unconditional 2): `scifig render` plan mode wires biomedical + journal + palette without mutating fig1.py."""
    from scifig.contract import load_contract
    from scifig.palette import audit_palette_contracts, load_paper_palette

    ws = _setup_four_panel_workspace(
        superplot_data,
        oncology_rct_cohort,
        genomics_de_tables,
        tmp_path,
        generate_cli_stats=False,
    )
    orig_fig1_source = ws["fig1_py"].read_text(encoding="utf-8")

    # Verify canonical_palette_sha256 binds cleanly under strict palette audit
    palette_findings = audit_palette_contracts(
        load_paper_palette(ws["palette_path"]),
        [load_contract(ws["contract_path"])],
        strict=True,
    )
    assert palette_findings == [], (
        f"Expected clean strict palette contract binding, got findings={palette_findings!r}"
    )

    plan_dir = tmp_path / "fignimble_plan"
    res = run_scifig_cli(
        [
            "render",
            str(ws["render_spec_path"]),
            "--contract",
            str(ws["contract_path"]),
            "--out-dir",
            str(plan_dir),
        ],
        cwd=tmp_path,
    ).assert_ok()

    # Must NOT execute in plan mode and must NOT mutate fig1.py
    assert res.get("executed") is False
    assert ws["fig1_py"].read_text(encoding="utf-8") == orig_fig1_source

    run_json_candidates = list(plan_dir.rglob("fignimble-run.json"))
    assert run_json_candidates, (
        f"Expected fignimble-run.json inside {plan_dir}; generated_files={res.get('generated_files')!r}"
    )
    run_cfg = json.loads(run_json_candidates[0].read_text(encoding="utf-8"))
    assert Path(run_cfg["source"]).resolve() == ws["fig1_py"].resolve()
    assert run_cfg.get("domain_profile") == "biomedical", (
        f"fignimble-run.json missing domain_profile='biomedical': {run_cfg!r}"
    )
    assert run_cfg.get("journal_profile") is not None, (
        f"fignimble-run.json did not propagate verified journal_profile: {run_cfg!r}"
    )
    assert isinstance(run_cfg.get("palette"), dict), (
        f"fignimble-run.json did not propagate frozen paper_palette: {run_cfg!r}"
    )
    assert run_cfg["palette"].get("palette_id") == "biomed_paper_palette_v1"
    assert run_cfg["palette"].get("palette_sha256") == ws["palette_sha"]


@pytest.mark.requires_fignimble
def test_scenario7_native_fignimble_execution_and_audit(
    superplot_data: dict[str, Any],
    oncology_rct_cohort: dict[str, Any],
    genomics_de_tables: dict[str, Any],
    tmp_path: Path,
) -> None:
    """Scenario 7 (Conditional Native 3): Execute native Fignimble composition, audit 180 mm PDF & manifest."""
    pytest.importorskip("fignimble")

    from scifig import qc

    ws = _setup_four_panel_workspace(superplot_data, oncology_rct_cohort, genomics_de_tables, tmp_path)
    workdir = tmp_path / "fignimble_exec"

    exec_res = run_scifig_cli(
        [
            "render",
            str(ws["render_spec_path"]),
            "--contract",
            str(ws["contract_path"]),
            "--out-dir",
            str(workdir),
            "--execute",
            "--cwd",
            str(tmp_path),
        ],
        cwd=tmp_path,
        timeout=120,
    ).assert_ok()
    assert exec_res.get("executed") is True

    out_pdf: Path = ws["out_pdf"]
    assert_valid_pdf(out_pdf)

    info_candidates = list(workdir.rglob("*info*.json"))
    geom_candidates = list(workdir.rglob("*geometry*.json"))
    assert info_candidates, f"Missing fignimble-info.json in {workdir}"
    assert geom_candidates, f"Missing fignimble-geometry.json in {workdir}"
    info_path = info_candidates[0]
    geom_path = geom_candidates[0]

    # Audit composite PDF dimensions (180 mm ± 1 mm), font compliance, and forbidden QC codes
    pdf_report = assert_qc_clean(
        out_pdf,
        allow_warnings=True,
        forbid_codes=("replacement_glyph", "text_outside_page", "no_extractable_text", "missing_or_empty"),
    )
    width_mm = first_not_none(
        pdf_report.get("width_mm"),
        (float(pdf_report["width_pt"]) * 25.4 / 72.0) if pdf_report.get("width_pt") is not None else None,
        (float(pdf_report["pages"][0]["width_mm"]) if pdf_report.get("pages") and pdf_report["pages"][0].get("width_mm") is not None else None),
        (float(pdf_report["pages"][0]["width_pt"]) * 25.4 / 72.0 if pdf_report.get("pages") and pdf_report["pages"][0].get("width_pt") is not None else None),
    )
    assert width_mm is not None, f"audit_pdf report missing page width: {pdf_report!r}"
    assert float(width_mm) == pytest.approx(180.0, abs=1.0), (
        f"Composite Fignimble PDF width {width_mm} mm != expected 180 mm ± 1 mm"
    )

    journal_audit = qc.audit_against_journal_profile(
        [pdf_report],
        json.loads(ws["journal_profile_path"].read_text(encoding="utf-8")),
    )
    j_codes = {f.get("code") for f in journal_audit["findings"]}
    assert "journal_font_too_small" not in j_codes, (
        f"Journal min_font violation: {journal_audit['findings']!r}"
    )
    assert "journal_width_exceeds_maximum" not in j_codes, (
        f"Journal width violation: {journal_audit['findings']!r}"
    )
    min_font_pt = pdf_report.get("min_font_pt")
    assert min_font_pt is not None and float(min_font_pt) >= 6.0 - 0.05, (
        f"Composite Fignimble PDF min_font_pt {min_font_pt!r} violates verified journal min_font=6.0 pt"
    )

    audit_cli = run_scifig_cli(
        [
            "audit",
            str(out_pdf),
            "--contract",
            str(ws["contract_path"]),
            "--journal-profile",
            str(ws["journal_profile_path"]),
            "--geometry",
            str(geom_path),
        ],
        cwd=tmp_path,
    ).assert_ok()
    assert audit_cli["summary"]["error"] == 0

    # Manifest with --fignimble-report & --stats -> repro-check exit 0
    manifest_path = tmp_path / "manifest.json"
    run_scifig_cli(
        [
            "manifest",
            str(ws["contract_path"]),
            "--renderer", "fignimble",
            "--fignimble-report", str(info_path),
            "--stats", str(ws["stats_a_path"]),
            "--stats", str(ws["stats_b_path"]),
            "--input", str(superplot_data["tsv"]),
            "--input", str(oncology_rct_cohort["survival_tsv"]),
            "--input", str(genomics_de_tables["deseq2_tsv"]),
            "--code", str(ws["fig1_py"]),
            "--output", str(out_pdf),
            "--project-root", str(tmp_path),
            "--write", str(manifest_path),
        ],
        cwd=tmp_path,
    ).assert_ok()

    repro = run_scifig_cli(
        ["repro-check", str(manifest_path), "--project-root", str(tmp_path)],
        cwd=tmp_path,
    ).assert_ok()
    assert repro["ok"] is True and repro["reasons"] == []
