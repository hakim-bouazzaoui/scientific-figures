from __future__ import annotations

from pathlib import Path

import pytest

from scifig.adapters import complexheatmap
from scifig.qc import audit_pdf
from scifig.template_plots import render_template
from scifig.templates import get_template, init_template


@pytest.mark.parametrize(
    ("template_id", "table", "options"),
    [
        (
            "distribution-box",
            "group\tvalue\nA\t1\nA\t2\nA\t3\nB\t2\nB\t4\nB\t5\n",
            {},
        ),
        (
            "distribution-violin",
            "group\tvalue\nA\t1\nA\t2\nA\t3\nB\t2\nB\t4\nB\t5\n",
            {},
        ),
        (
            "distribution-histogram",
            "group\tvalue\nA\t1\nA\t2\nA\t3\nB\t2\nB\t4\nB\t5\n",
            {"bins": 4},
        ),
    ],
)
def test_distribution_templates_render_clean_pdf(
    tmp_path: Path, template_id: str, table: str, options: dict
) -> None:
    pytest.importorskip("fitz")
    data = tmp_path / f"{template_id}.tsv"
    data.write_text(table, encoding="utf-8")
    output = tmp_path / f"{template_id}.pdf"
    render_template(template_id, data, output, options=options)
    report = audit_pdf(output)
    assert not [item for item in report["findings"] if item["severity"] == "error"]
    assert not [item for item in report["findings"] if item["code"] == "text_outside_page"]


def test_multiomics_template_is_adapter_ready() -> None:
    template = get_template("multiomics-heatmap")
    assert template["status"] == "adapter-ready"
    assert template["renderer_id"] == "complexheatmap"


def test_multiomics_script_wires_annotations_and_split_fields(tmp_path: Path) -> None:
    spec = {
        "schema_version": 1,
        "renderer_id": "complexheatmap",
        "figure_type": "multiomics-heatmap",
        "inputs": {
            "matrix": "matrix.tsv",
            "top_annotation": "samples.tsv",
            "row_annotation": "features.tsv",
        },
        "output": {"path": "figure.pdf", "width_in": 8, "height_in": 6, "dpi": 300},
        "options": {
            "column_split_field": "cohort",
            "row_split_field": "omic_layer",
        },
    }
    plan = complexheatmap.plan(spec, tmp_path)
    script = Path(plan["generated_files"][0]).read_text(encoding="utf-8")
    assert "HeatmapAnnotation(df=top_df)" in script
    assert "rowAnnotation(df=row_df)" in script
    assert 'column_split=top_df[["cohort"]]' in script
    assert 'row_split=row_df[["omic_layer"]]' in script
    assert "Missing sample annotation rows" in script
    assert "Missing feature annotation rows" in script


def test_multiomics_scaffold_does_not_force_optional_annotations(tmp_path: Path) -> None:
    result = init_template(
        "multiomics-heatmap",
        "fig_multiomics",
        tmp_path,
        data="matrix.tsv",
    )
    render = Path(result["render_spec"]).read_text(encoding="utf-8")
    assert "matrix.tsv" in render
    assert "REPLACE_WITH_TOP" not in render
    assert "REPLACE_WITH_ROW" not in render
