"""TDD tests for all 12 new cross-discipline R, nf-metro, and svg-compose adapters."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

from scifig.adapters import (
    consort_r,
    forestploter_r,
    ggalluvial_r,
    ggplot2_r,
    ggraph_r,
    ggsurvfit_r,
    ggtree_r,
    gt_table_r,
    nf_metro,
    plotgardener_r,
    shapviz_r,
    svg_compose,
)
from scifig.adapters.base import dependency_findings, execute_adapter_plan


def _spec(
    renderer_id: str,
    figure_type: str,
    output: Path,
    *,
    inputs: dict | None = None,
    options: dict | None = None,
    width_in: float | None = 6.5,
    height_in: float | None = 4.2,
    width_mm: float | None = None,
    height_mm: float | None = None,
) -> dict:
    out: dict = {"path": str(output), "dpi": 300}
    if width_mm is not None:
        out["width_mm"] = width_mm
    elif width_in is not None:
        out["width_in"] = width_in
    if height_mm is not None:
        out["height_mm"] = height_mm
    elif height_in is not None:
        out["height_in"] = height_in
    return {
        "schema_version": 1,
        "renderer_id": renderer_id,
        "figure_type": figure_type,
        "inputs": inputs or {},
        "output": out,
        "options": options or {},
    }


def _assert_clean_r_script(script_text: str) -> None:
    lower = script_text.lower()
    assert "install.packages(" not in lower
    assert "biocmanager::install(" not in lower
    assert "rpy2" not in lower
    assert "scifig_theme.R" in script_text


@pytest.mark.parametrize(
    "figure_type,expected_token,extra_options",
    [
        ("lollipop-dumbbell", "geom_segment", {"columns": {"category": "label", "value": "val"}}),
        ("raincloud", "ggdist", {"columns": {"group": "arm", "value": "score"}}),
        ("ridgeline", "ggridges", {"columns": {"group": "arm", "value": "score"}}),
        ("calibration-curve", "geom_abline", {"columns": {"prob": "pred", "outcome": "obs"}}),
        ("causal-dag", "ggdag", {"edges": [{"from": "X", "to": "Y"}, {"from": "Z", "to": "X"}, {"from": "Z", "to": "Y"}]}),
        ("contour-field", "metR", {"columns": {"x": "x", "y": "y", "z": "z"}}),
        ("volcano-r", "p_zero_cap", {"columns": {"gene": "gene", "log2fc": "log2FC", "padj": "padj"}}),
        ("decision-curve-analysis", "dcurves", {"formula": "outcome ~ risk_score"}),
        ("single-cell-umap", "ggrastr", {"columns": {"x": "UMAP_1", "y": "UMAP_2", "cluster": "cell_type"}}),
        ("scaling-law", "scale_x_log10", {"columns": {"x": "params", "y": "loss"}}),
    ],
)
def test_ggplot2_r_all_ten_declarative_templates(
    tmp_path: Path, figure_type: str, expected_token: str, extra_options: dict
):
    data = tmp_path / "data.tsv"
    data.write_text("label\tval\nA\t1\n", encoding="utf-8")
    inputs = {} if figure_type == "causal-dag" else {"data": str(data)}
    spec = _spec(
        "ggplot2-r",
        figure_type,
        tmp_path / f"{figure_type}.svg",
        inputs=inputs,
        options={**extra_options, "palette": {"primary": "#0F4D92"}, "formats": ["svg", "pdf"]},
        width_mm=160.0,
        height_mm=95.0,
    )
    plan = ggplot2_r.plan(spec, tmp_path / f"plan_{figure_type}")
    assert plan["renderer_id"] == "ggplot2-r"
    assert plan["command"][0] == "Rscript"
    assert plan["executed"] is False
    script = Path(plan["command"][1]).read_text(encoding="utf-8")
    _assert_clean_r_script(script)
    assert expected_token in script
    # Must copy scifig_theme.R and tokens.json cleanly
    assert any(Path(f).name == "scifig_theme.R" for f in plan["generated_files"])


def test_ggplot2_r_custom_script_mode(tmp_path: Path):
    user_r = tmp_path / "my_custom_plot.R"
    user_r.write_text("library(ggplot2)\n", encoding="utf-8")
    spec = _spec(
        "ggplot2-r",
        "faceted-ggplot",
        tmp_path / "custom.svg",
        inputs={"script": str(user_r)},
        options={"tokens": {"typography": {"resolved_family": "Liberation Sans"}}},
    )
    plan = ggplot2_r.plan(spec, tmp_path / "plan_custom")
    script = Path(plan["command"][1]).read_text(encoding="utf-8")
    _assert_clean_r_script(script)
    assert "my_custom_plot.R" in script
    assert "SCIFIG_TOKENS_PATH" in script


def test_consort_r_plan_uses_svglite_open_first_and_miter(tmp_path: Path):
    spec = _spec(
        "consort-r",
        "consort-flow",
        tmp_path / "consort.svg",
        options={
            "steps": [
                {"kind": "box", "text": "Assessed (n = 240)"},
                {"kind": "side_box", "text": "Excluded (n = 21)"},
                {"kind": "box", "text": "Included (n = 219)"},
                {"kind": "split", "texts": ["Retrospective (n = 76)", "Prospective (n = 143)"]},
            ]
        },
        width_mm=160.0,
        height_mm=80.0,
    )
    plan = consort_r.plan(spec, tmp_path / "plan_consort")
    assert plan["renderer_id"] == "consort-r"
    script = Path(plan["command"][1]).read_text(encoding="utf-8")
    _assert_clean_r_script(script)
    # svglite-open-first invariant: scifig_with_svg_device MUST open BEFORE consort::build_grid
    assert script.index("scifig_with_svg_device") < script.index("consort::build_grid")
    assert 'stroke_linejoin = "miter"' in script


def test_ggalluvial_r_plan_enforces_mass_conservation_and_fallback(tmp_path: Path):
    data = tmp_path / "flows.tsv"
    data.write_text("stage1\tstage2\tn\nA\tX\t60\nA\tY\t40\n", encoding="utf-8")
    spec = _spec(
        "ggalluvial-r",
        "alluvial",
        tmp_path / "alluvial.svg",
        inputs={"data": str(data)},
        options={"axes": ["stage1", "stage2"], "weight": "n", "expected_total": 100},
    )
    plan = ggalluvial_r.plan(spec, tmp_path / "plan_alluvial")
    assert plan["renderer_id"] == "ggalluvial-r"
    script = Path(plan["command"][1]).read_text(encoding="utf-8")
    _assert_clean_r_script(script)
    assert "stopifnot(" in script
    assert "100" in script
    assert "ggalluvial" in script
    # Pure ggplot2 cubic bezier fallback present when ggalluvial unavailable
    assert "bezier" in script.lower() or "cubic" in script.lower()


def test_ggsurvfit_r_plan_and_explicit_pvalue_enforcement(tmp_path: Path):
    data = tmp_path / "surv.tsv"
    data.write_text("time\tstatus\tarm\n12\t1\tA\n24\t0\tB\n", encoding="utf-8")

    # Star-only notation MUST be rejected in survival/oncology (SII-06)
    bad_spec = _spec(
        "ggsurvfit-r",
        "kaplan-meier-r",
        tmp_path / "km.svg",
        inputs={"data": str(data)},
        options={"pvalue_style": "stars"},
    )
    with pytest.raises(ValueError, match="explicit p-values"):
        ggsurvfit_r.plan(bad_spec, tmp_path / "plan_bad_km")

    km_spec = _spec(
        "ggsurvfit-r",
        "kaplan-meier-r",
        tmp_path / "km.svg",
        inputs={"data": str(data)},
        options={"time": "time", "status": "status", "group": "arm", "show_pvalue": True},
    )
    plan = ggsurvfit_r.plan(km_spec, tmp_path / "plan_km")
    assert plan["renderer_id"] == "ggsurvfit-r"
    script = Path(plan["command"][1]).read_text(encoding="utf-8")
    _assert_clean_r_script(script)
    assert "ggsurvfit::survfit2" in script
    assert "add_risktable" in script
    assert "ggsurvfit_build" in script

    # Competing risks via ggcuminc
    cr_spec = _spec(
        "ggsurvfit-r",
        "competing-risks",
        tmp_path / "cuminc.svg",
        inputs={"data": str(data)},
        options={"time": "time", "status": "status", "group": "tx-arm"},
    )
    cr_plan = ggsurvfit_r.plan(cr_spec, tmp_path / "plan_cr")
    cr_script = Path(cr_plan["command"][1]).read_text(encoding="utf-8")
    assert "ggcuminc" in cr_script
    assert "factor(tx-arm)" not in cr_script
    assert 'df[["tx-arm"]]' in cr_script


def test_forestploter_ggraph_shapviz_ggtree_plotgardener_gt_table_plans(tmp_path: Path):
    tbl = tmp_path / "table.tsv"
    tbl.write_text("a\tb\n1\t2\n", encoding="utf-8")

    # 1. forestploter_r
    fp_plan = forestploter_r.plan(
        _spec(
            "forestploter-r",
            "forest-table",
            tmp_path / "forest.svg",
            inputs={"data": str(tbl)},
            options={"table_columns": ["Subgroup", "HR (95% CI)"], "x_trans": "log", "ref_line": 1.0},
        ),
        tmp_path / "plan_fp",
    )
    assert fp_plan["renderer_id"] == "forestploter-r"
    fp_script = Path(fp_plan["command"][1]).read_text(encoding="utf-8")
    _assert_clean_r_script(fp_script)
    assert "forestploter::forest" in fp_script
    assert "get_wh" in fp_script or "convertWidth" in fp_script

    # 2. ggraph_r
    gg_plan = ggraph_r.plan(
        _spec(
            "ggraph-r",
            "pathway-network",
            tmp_path / "net.svg",
            inputs={"edges": str(tbl)},
            options={"layout": "stress", "seed": 123},
        ),
        tmp_path / "plan_ggraph",
    )
    assert gg_plan["renderer_id"] == "ggraph-r"
    gg_script = Path(gg_plan["command"][1]).read_text(encoding="utf-8")
    _assert_clean_r_script(gg_script)
    assert "set.seed(123)" in gg_script
    assert "ggraph::ggraph" in gg_script and "tidygraph::tbl_graph" in gg_script

    # 3. shapviz_r
    shap_f = tmp_path / "shap.tsv"
    feat_f = tmp_path / "feat.tsv"
    shap_f.write_text("f1\tf2\n0.2\t-0.1\n", encoding="utf-8")
    feat_f.write_text("f1\tf2\n1.0\t2.0\n", encoding="utf-8")
    for kind, fn_name in (
        ("shap-beeswarm", "sv_importance"),
        ("shap-waterfall", "sv_waterfall"),
        ("shap-force", "sv_force"),
        ("shap-dependence", "sv_dependence"),
    ):
        sv_plan = shapviz_r.plan(
            _spec(
                "shapviz-r",
                kind,
                tmp_path / f"{kind}.svg",
                inputs={"shap_matrix": str(shap_f), "feature_matrix": str(feat_f)},
                options={"feature": "f1", "row_id": 1},
            ),
            tmp_path / f"plan_{kind}",
        )
        assert sv_plan["renderer_id"] == "shapviz-r"
        sv_script = Path(sv_plan["command"][1]).read_text(encoding="utf-8")
        _assert_clean_r_script(sv_script)
        assert "shapviz::shapviz" in sv_script
        assert fn_name in sv_script
        assert "stopifnot(" in sv_script

    # 4. ggtree_r
    nwk = tmp_path / "tree.nwk"
    nwk.write_text("(A:0.1,B:0.2);\n", encoding="utf-8")
    tree_plan = ggtree_r.plan(
        _spec(
            "ggtree-r",
            "phylogeny-multi-ring",
            tmp_path / "tree.svg",
            inputs={"tree": str(nwk), "annotations": str(tbl)},
            options={"layout": "circular", "rings": [{"column": "clade", "geom": "tile"}]},
        ),
        tmp_path / "plan_ggtree",
    )
    assert tree_plan["renderer_id"] == "ggtree-r"
    tree_script = Path(tree_plan["command"][1]).read_text(encoding="utf-8")
    _assert_clean_r_script(tree_script)
    assert "ggtree::ggtree" in tree_script
    assert "ggtreeExtra" in tree_script
    assert "new_scale_fill" in tree_script

    # 5. plotgardener_r
    pg_plan = plotgardener_r.plan(
        _spec(
            "plotgardener-r",
            "gwas-locus-zoom",
            tmp_path / "locus.pdf",
            inputs={"tracks": [{"type": "signal", "file": str(tbl), "label": "ATAC"}]},
            options={"region": "chr7:55000000-55200000", "assembly": "hg38"},
        ),
        tmp_path / "plan_pg",
    )
    assert pg_plan["renderer_id"] == "plotgardener-r"
    pg_script = Path(pg_plan["command"][1]).read_text(encoding="utf-8")
    _assert_clean_r_script(pg_script)
    assert "plotgardener::pageCreate" in pg_script
    assert "showGuides = FALSE" in pg_script

    # 6. gt_table_r
    gt_plan = gt_table_r.plan(
        _spec(
            "gt-table-r",
            "table1-demographics",
            tmp_path / "table1.html",
            inputs={"data": str(tbl)},
            options={"by": "arm", "sparkline_column": "trend"},
        ),
        tmp_path / "plan_gt",
    )
    assert gt_plan["renderer_id"] == "gt-table-r"
    gt_script = Path(gt_plan["command"][1]).read_text(encoding="utf-8")
    _assert_clean_r_script(gt_script)
    assert "gt::" in gt_script
    assert "gtsummary" in gt_script


def test_nf_metro_and_svg_compose_plans_and_missing_executable_checks(tmp_path: Path, monkeypatch):
    mmd = tmp_path / "pipe.mmd"
    mmd.write_text("%%metro line: main | Main | #0F6E6E\ngraph LR\n  a[A] -->|main| b[B]\n", encoding="utf-8")

    # SVG direct mode
    plan_svg = nf_metro.plan(
        _spec("nf-metro", "metro-pipeline", tmp_path / "pipe.svg", inputs={"mermaid": str(mmd)}),
        tmp_path / "plan_metro_svg",
    )
    assert plan_svg["renderer_id"] == "nf-metro"
    assert plan_svg["command"][0] == "nf-metro"
    theme_files = [Path(f) for f in plan_svg["generated_files"] if str(f).endswith(".yaml")]
    assert theme_files
    theme_data = yaml.safe_load(theme_files[0].read_text(encoding="utf-8"))
    assert theme_data["light"]["section_fill"] == "none"
    assert theme_data["section_stroke_width"] == 0

    # Multi-format PDF/PNG mode uses clean wrapper script
    plan_multi = nf_metro.plan(
        _spec(
            "nf-metro",
            "metro-pipeline",
            tmp_path / "pipe.pdf",
            inputs={"mermaid": str(mmd)},
            options={"formats": ["svg", "pdf", "png"]},
        ),
        tmp_path / "plan_metro_multi",
    )
    assert any(str(f).endswith(".py") for f in plan_multi["generated_files"])
    assert any(d["name"] == "nf-metro" for d in plan_multi["dependencies"])

    # Missing executable reported cleanly by dependency_findings & execute_adapter_plan
    monkeypatch.setattr(shutil, "which", lambda _name: None)
    findings = dependency_findings(plan_svg)
    assert any(f["dependency"] == "nf-metro" and f["severity"] == "warning" for f in findings)
    with pytest.raises(RuntimeError, match="missing adapter dependencies"):
        execute_adapter_plan(plan_svg)

    # Non-zero subprocess exit code propagates cleanly with stderr context
    monkeypatch.setattr(shutil, "which", lambda name: f"/usr/bin/{name}")
    monkeypatch.setattr(
        subprocess,
        "run",
        lambda cmd, **kwargs: subprocess.CompletedProcess(cmd, 1, "", "simulated nf-metro error"),
    )
    with pytest.raises(RuntimeError, match="simulated nf-metro error"):
        execute_adapter_plan(plan_svg)

    # svg_compose adapter plan (inline panels)
    s1 = tmp_path / "p1.svg"
    s1.write_text('<svg xmlns="http://www.w3.org/2000/svg" width="100pt" height="50pt" viewBox="0 0 100 50"><rect width="100" height="50" fill="#fff"/></svg>', encoding="utf-8")
    comp_plan = svg_compose.plan(
        _spec(
            "svg-compose",
            "svg-composite",
            tmp_path / "out_plate.svg",
            options={
                "figure_id": "plate1",
                "panels": [{"id": "A", "label": "A", "backend": "raw-svg", "svg": str(s1)}],
                "formats": ["svg"],
            },
        ),
        tmp_path / "plan_compose",
    )
    assert comp_plan["renderer_id"] == "svg-compose"
    assert "scifig.compose.cli" in comp_plan["command"]
    assert any(Path(f).name == "compose.yaml" for f in comp_plan["generated_files"])


def test_svg_compose_rebases_relative_paths_from_external_compose_spec(tmp_path: Path):
    proj_dir = tmp_path / "proj"
    (proj_dir / "panels").mkdir(parents=True)
    (proj_dir / "anchors").mkdir(parents=True)
    panel_svg = proj_dir / "panels" / "a.svg"
    panel_svg.write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" width="120pt" height="60pt" viewBox="0 0 120 60">'
        '<rect x="5" y="5" width="40" height="20" fill="#0F4D92"/></svg>',
        encoding="utf-8",
    )
    anchor_file = proj_dir / "anchors" / "a_anchors.json"
    anchor_file.write_text(
        '{"schema_version": 1, "units": "pt", "width_pt": 120.0, "height_pt": 60.0, '
        '"anchors": {"slot1": {"cx": 80.0, "cy": 30.0, "size": 12.0}}}',
        encoding="utf-8",
    )
    ext_spec = proj_dir / "compose.yaml"
    ext_spec.write_text(
        yaml.safe_dump(
            {
                "schema_version": 1,
                "figure_id": "rebased_fig",
                "layout": {"mode": "vertical_stack", "width_mm": 120.0},
                "panels": [
                    {
                        "id": "A",
                        "label": "A",
                        "backend": "raw-svg",
                        "svg": "panels/a.svg",
                        "anchors": "anchors/a_anchors.json",
                        "overlays": [
                            {
                                "icon": "brain_cns",
                                "anchor": {
                                    "type": "slot_manifest",
                                    "anchor_id": "slot1",
                                    "manifest": "anchors/a_anchors.json",
                                },
                                "size": 12.0,
                            }
                        ],
                    }
                ],
                "export": {"formats": ["svg"], "export_modules": False},
            }
        ),
        encoding="utf-8",
    )

    out_svg = tmp_path / "rendered" / "rebased_plate.svg"
    plan_ext = svg_compose.plan(
        _spec(
            "svg-compose",
            "svg-composite",
            out_svg,
            inputs={"compose_spec": str(ext_spec)},
            options={"formats": ["svg"], "export_modules": False},
        ),
        tmp_path / "separate_plan_dir",
    )
    res = execute_adapter_plan(plan_ext)
    assert res["returncode"] == 0
    assert out_svg.is_file()
    svg_text = out_svg.read_text(encoding="utf-8")
    assert 'data-icon-id="brain_cns"' in svg_text


@pytest.mark.requires_r("ggplot2", "svglite", "ggalluvial")
def test_live_ggplot2_r_and_ggalluvial_r_adapter_execution(tmp_path: Path):
    # Live execution of ggplot2_r lollipop-dumbbell
    lolli_tsv = tmp_path / "lolli.tsv"
    lolli_tsv.write_text("category\tvalue\nGlioblastoma\t64\nAstrocytoma\t31\nOligodendroglioma\t19\n", encoding="utf-8")
    out_lolli = tmp_path / "lolli.svg"
    plan_l = ggplot2_r.plan(
        _spec(
            "ggplot2-r",
            "lollipop-dumbbell",
            out_lolli,
            inputs={"data": str(lolli_tsv)},
            options={"columns": {"category": "category", "value": "value"}},
            width_mm=140.0,
            height_mm=65.0,
        ),
        tmp_path / "run_lolli",
    )
    res_l = execute_adapter_plan(plan_l)
    assert res_l["returncode"] == 0
    assert out_lolli.is_file() and "<svg" in out_lolli.read_text(encoding="utf-8")

    # Live execution of ggalluvial_r with runtime mass conservation
    alluv_tsv = tmp_path / "alluv.tsv"
    alluv_tsv.write_text("stage1\tstage2\tn\nCohort\tRetrospective\t76\nCohort\tProspective\t143\n", encoding="utf-8")
    out_alluv = tmp_path / "alluv.svg"
    plan_a = ggalluvial_r.plan(
        _spec(
            "ggalluvial-r",
            "alluvial",
            out_alluv,
            inputs={"data": str(alluv_tsv)},
            options={"axes": ["stage1", "stage2"], "weight": "n", "expected_total": 219},
            width_mm=150.0,
            height_mm=70.0,
        ),
        tmp_path / "run_alluv",
    )
    res_a = execute_adapter_plan(plan_a)
    assert res_a["returncode"] == 0
    assert out_alluv.is_file() and "<svg" in out_alluv.read_text(encoding="utf-8")


@pytest.mark.requires_nf_metro
@pytest.mark.requires_svg_render
def test_live_nf_metro_and_svg_compose_adapter_execution(tmp_path: Path):
    mmd = tmp_path / "live_pipe.mmd"
    mmd.write_text(
        "%%metro line: main | Core pipeline | #0F6E6E\ngraph LR\n  subgraph s1 [ ]\n    a[FASTQ]\n    b[Align]\n    a -->|main| b\n  end\n",
        encoding="utf-8",
    )
    metro_out = tmp_path / "metro_out.svg"
    plan_m = nf_metro.plan(
        _spec("nf-metro", "metro-pipeline", metro_out, inputs={"mermaid": str(mmd)}),
        tmp_path / "run_metro",
    )
    res_m = execute_adapter_plan(plan_m)
    assert res_m["returncode"] == 0
    assert metro_out.is_file()

    # Now compose via svg_compose adapter!
    comp_out = tmp_path / "final_plate" / "plate.svg"
    plan_c = svg_compose.plan(
        _spec(
            "svg-compose",
            "svg-composite",
            comp_out,
            options={
                "figure_id": "plate",
                "panels": [{"id": "A", "label": "A", "backend": "nf-metro", "svg": str(metro_out)}],
                "formats": ["svg", "pdf", "png"],
            },
        ),
        tmp_path / "run_compose",
    )
    res_c = execute_adapter_plan(plan_c)
    assert res_c["returncode"] == 0
    assert comp_out.is_file()
    assert comp_out.with_suffix(".pdf").is_file()
    assert comp_out.with_suffix(".png").is_file()
