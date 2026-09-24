from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")

from scifig.adapters import plan_adapter
from scifig.main_cli import main
from scifig.render_spec import load_render_spec
from scifig.template_plots import render_template
from scifig.templates import get_template, init_template, list_templates


def test_catalog_has_cross_domain_templates():
    ids = {item["id"] for item in list_templates()}
    for expected in {
        "roc",
        "kaplan-meier",
        "oncoprint",
        "cnv-profile",
        "variant-lollipop",
        "genomic-tracks",
        "circos-sv",
        "upset",
        "ml-architecture",
    }:
        assert expected in ids
    assert get_template("oncoprint")["renderer_id"] == "complexheatmap"


def test_template_init_creates_contract_and_render_spec(tmp_path: Path):
    result = init_template("oncoprint", "fig-onco", tmp_path / "fig-onco", claim="Alteration landscape")
    assert Path(result["contract"]).is_file()
    spec = load_render_spec(result["render_spec"])
    assert spec["renderer_id"] == "complexheatmap"
    assert spec["figure_type"] == "oncoprint"


def test_core_roc_template_renders(tmp_path: Path):
    data = tmp_path / "roc.tsv"
    data.write_text("y_true\tscore\n0\t0.1\n1\t0.9\n1\t0.8\n0\t0.2\n", encoding="utf-8")
    outputs = render_template("roc", data, tmp_path / "roc.pdf")
    assert Path(outputs[0]).is_file()


def test_km_template_does_not_require_pvalue(tmp_path: Path):
    data = tmp_path / "km.tsv"
    data.write_text("duration\tevent\tgroup\n2\t1\tA\n3\t0\tA\n1\t1\tB\n4\t0\tB\n", encoding="utf-8")
    outputs = render_template("kaplan-meier", data, tmp_path / "km.pdf")
    assert Path(outputs[0]).is_file()


def test_matplotlib_adapter_plan_for_template(tmp_path: Path):
    data = tmp_path / "roc.tsv"
    data.write_text("y_true\tscore\n0\t0.1\n1\t0.9\n", encoding="utf-8")
    spec = {
        "schema_version": 1,
        "renderer_id": "matplotlib",
        "figure_type": "roc",
        "inputs": {"data": str(data)},
        "output": {"path": str(tmp_path / "roc.pdf"), "dpi": 300},
        "options": {"template_id": "roc", "delimiter": "\t"},
    }
    plan = plan_adapter(spec, tmp_path / "plan")
    assert plan["renderer_id"] == "matplotlib"
    assert "render_matplotlib_template.py" in plan["generated_files"][0]


def test_template_cli_list_and_init(tmp_path: Path, capsys):
    assert main(["template", "list"]) == 0
    assert "oncoprint" in capsys.readouterr().out
    target = tmp_path / "x"
    assert main(["template", "init", "roc", "fig1", "--out-dir", str(target), "--claim", "Performance"]) == 0
    assert (target / "contract.yaml").is_file()
    assert (target / "render.yaml").is_file()


def test_template_status_filter_is_explicit(capsys):
    assert main(["template", "list", "--status", "scaffold-only"]) == 0
    output = capsys.readouterr().out
    assert "ml-architecture" in output
    assert '"roc"' not in output
