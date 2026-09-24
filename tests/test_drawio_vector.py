from __future__ import annotations

import xml.etree.ElementTree as ET
from pathlib import Path

import pytest
import yaml

from scifig.adapters import plan_adapter
from scifig.templates import get_template, init_template


def _tables(tmp_path: Path) -> tuple[Path, Path]:
    nodes = tmp_path / "nodes.tsv"
    edges = tmp_path / "edges.tsv"
    nodes.write_text(
        "id\tlabel\tkind\tshape\n"
        "input\tInput cohort\tDATA\trounded\n"
        "model\tMultimodal model\tMODEL\trounded\n"
        "note\tInterpretive layer\tILLUSTRATION\tdiamond\n"
        "output\tClinical output\tDATA\tellipse\n",
        encoding="utf-8",
    )
    edges.write_text(
        "source\ttarget\tlabel\n"
        "input\tmodel\tfeatures\n"
        "model\tnote\tinterpretation\n"
        "note\toutput\tresult\n",
        encoding="utf-8",
    )
    return nodes, edges


def _spec(nodes: Path, edges: Path, output: Path, figure_type: str = "architecture") -> dict:
    return {
        "schema_version": 1,
        "renderer_id": "drawio-vector",
        "figure_type": figure_type,
        "inputs": {"nodes": str(nodes), "edges": str(edges)},
        "output": {"path": str(output), "width_in": 10, "height_in": 6, "dpi": 300},
        "options": {"delimiter": "\\t", "orientation": "horizontal"},
    }


def test_drawio_adapter_generates_editable_source_and_preview(tmp_path: Path) -> None:
    nodes, edges = _tables(tmp_path)
    output = tmp_path / "diagram.drawio"
    plan = plan_adapter(_spec(nodes, edges, output), tmp_path / "plan")
    assert plan["renderer_id"] == "drawio-vector"
    assert plan["command"] is None
    assert output.is_file()
    preview = Path(plan["analysis"]["preview_svg"])
    assert preview.is_file()
    root = ET.parse(output).getroot()
    cells = root.findall(".//mxCell")
    vertex_ids = {cell.attrib["id"] for cell in cells if cell.attrib.get("vertex") == "1"}
    assert vertex_ids == {"input", "model", "note", "output"}
    edge_cells = [cell for cell in cells if cell.attrib.get("edge") == "1"]
    assert len(edge_cells) == 3
    assert all(cell.attrib["source"] in vertex_ids and cell.attrib["target"] in vertex_ids for cell in edge_cells)
    source_text = output.read_text(encoding="utf-8")
    assert 'compressed="false"' in source_text
    assert "dashed=1" in source_text
    assert "#DDF3DE" in source_text
    assert "#0F4D92" in source_text


def test_drawio_preview_is_valid_svg_and_rasterizable(tmp_path: Path) -> None:
    cairosvg = pytest.importorskip("cairosvg")
    nodes, edges = _tables(tmp_path)
    plan = plan_adapter(_spec(nodes, edges, tmp_path / "diagram.drawio"), tmp_path / "plan")
    preview = Path(plan["analysis"]["preview_svg"])
    ET.parse(preview)
    png = tmp_path / "preview.png"
    cairosvg.svg2png(url=str(preview), write_to=str(png))
    assert png.stat().st_size > 1000


def test_drawio_adapter_rejects_unknown_edge_node(tmp_path: Path) -> None:
    nodes, edges = _tables(tmp_path)
    edges.write_text("source\ttarget\ninput\tmissing\n", encoding="utf-8")
    with pytest.raises(ValueError, match="unknown node"):
        plan_adapter(_spec(nodes, edges, tmp_path / "diagram.drawio"), tmp_path / "plan")


def test_drawio_external_export_is_plan_only_and_explicit(tmp_path: Path) -> None:
    nodes, edges = _tables(tmp_path)
    plan = plan_adapter(_spec(nodes, edges, tmp_path / "figure.pdf"), tmp_path / "plan")
    assert plan["command"][:3] == ["drawio", "--export", "--format"]
    assert {item["name"] for item in plan["dependencies"]} == {"drawio"}
    assert Path(plan["analysis"]["source_drawio"]).is_file()


@pytest.mark.parametrize("template_id", ["cohort-flow", "ml-architecture", "mechanism-workflow"])
def test_vector_templates_are_adapter_ready_and_scaffold_drawio(tmp_path: Path, template_id: str) -> None:
    template = get_template(template_id)
    assert template["status"] == "adapter-ready"
    assert template["renderer_id"] == "drawio-vector"
    result = init_template(template_id, f"fig_{template_id}", tmp_path / template_id)
    spec = yaml.safe_load(Path(result["render_spec"]).read_text(encoding="utf-8"))
    assert spec["output"]["path"].endswith("diagram.drawio")
    assert set(spec["inputs"]) == {"nodes", "edges"}
    assert spec["options"]["orientation"] == ("vertical" if template_id == "cohort-flow" else "horizontal")
