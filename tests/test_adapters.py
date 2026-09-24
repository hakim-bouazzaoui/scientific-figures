from __future__ import annotations

import json
from pathlib import Path

import yaml

from scifig.adapters import plan_adapter
from scifig.assets import audit_asset_manifest, load_asset_manifest, register_bioicon, search_bioicons
from scifig.cli import main
from scifig.render_spec import load_render_spec, save_render_spec


def spec(renderer_id: str, figure_type: str, output: Path, *, inputs=None, options=None):
    return {
        "schema_version": 1,
        "renderer_id": renderer_id,
        "figure_type": figure_type,
        "inputs": inputs or {},
        "output": {"path": str(output), "width_in": 6.0, "height_in": 5.0, "dpi": 300},
        "options": options or {},
    }


def test_pycirclize_chord_plan(tmp_path: Path):
    matrix = tmp_path / "matrix.tsv"
    matrix.write_text("id\tA\tB\nA\t0\t2\nB\t1\t0\n", encoding="utf-8")
    payload = spec("pycirclize", "chord", tmp_path / "chord.svg", inputs={"matrix": str(matrix)})
    plan = plan_adapter(payload, tmp_path / "plan")
    assert plan["renderer_id"] == "pycirclize"
    script = Path(plan["generated_files"][0])
    assert "Circos.chord_diagram" in script.read_text(encoding="utf-8")
    assert plan["executed"] is False


def test_pygenometracks_plan_writes_ini(tmp_path: Path):
    payload = spec(
        "pygenometracks",
        "genomic-tracks",
        tmp_path / "locus.pdf",
        inputs={"tracks": [{"section": "genes", "file": "genes.gtf", "title": "Genes", "height": 2}]},
        options={"region": "chr7:55000000-55200000"},
    )
    plan = plan_adapter(payload, tmp_path / "plan")
    ini = Path(plan["generated_files"][0])
    text = ini.read_text(encoding="utf-8")
    assert "[genes]" in text and "file = genes.gtf" in text
    assert "--region" in plan["command"]


def test_complexheatmap_oncoprint_plan(tmp_path: Path):
    matrix = tmp_path / "oncoprint.tsv"
    matrix.write_text("gene\tS1\nTP53\tSNV\n", encoding="utf-8")
    payload = spec(
        "complexheatmap",
        "oncoprint",
        tmp_path / "oncoprint.pdf",
        inputs={"matrix": str(matrix)},
        options={"alteration_colors": {"SNV": "#0F4D92"}},
    )
    plan = plan_adapter(payload, tmp_path / "plan")
    text = Path(plan["generated_files"][0]).read_text(encoding="utf-8")
    assert "ComplexHeatmap::oncoPrint" in text
    assert "SNV" in text


def test_maftools_plan_records_analysis_function(tmp_path: Path):
    payload = spec(
        "maftools",
        "oncoplot-maf",
        tmp_path / "oncoplot.pdf",
        inputs={"maf": "cohort.maf"},
        options={"args": {"top": 20}},
    )
    plan = plan_adapter(payload, tmp_path / "plan")
    assert plan["analysis"]["function"] == "oncoplot"
    assert plan["analysis"]["arguments"]["top"] == 20


def test_complexupset_and_forestplot_plans(tmp_path: Path):
    upset = spec(
        "complexupset",
        "upset",
        tmp_path / "upset.pdf",
        inputs={"data": "sets.tsv"},
        options={"sets": ["A", "B", "C"]},
    )
    up_plan = plan_adapter(upset, tmp_path / "upset_plan")
    assert "ComplexUpset::upset" in Path(up_plan["generated_files"][0]).read_text(encoding="utf-8")

    forest = spec(
        "forestplot-r",
        "forest-table",
        tmp_path / "forest.pdf",
        inputs={"data": "forest.tsv"},
    )
    forest_plan = plan_adapter(forest, tmp_path / "forest_plan")
    assert "forestplot::forestplot" in Path(forest_plan["generated_files"][0]).read_text(encoding="utf-8")


def test_viz_bio_cell_mol_handoff_preserves_classification(tmp_path: Path):
    payload = spec(
        "blender-biomedical",
        "molecular-3d",
        tmp_path / "scene.png",
        inputs={"structure": "example.pdb"},
        options={
            "scientific_goal": "Show variant location on a protein domain",
            "classification": {"DATA": ["PDB structure"], "MODEL": ["domain surface"], "ILLUSTRATION": ["variant halo"]},
        },
    )
    plan = plan_adapter(payload, tmp_path / "handoff")
    assert plan["command"] is None
    handoff = yaml.safe_load(Path(plan["generated_files"][0]).read_text(encoding="utf-8"))
    assert handoff["classification"]["DATA"] == ["PDB structure"]
    assert handoff["privacy"]["identifiable_patient_data_allowed"] is False


def test_bioicon_manifest_is_per_asset_and_searchable(tmp_path: Path):
    icon = tmp_path / "icon.svg"
    icon.write_text("<svg></svg>", encoding="utf-8")
    manifest = tmp_path / "bioicons.json"
    record = register_bioicon(
        manifest,
        icon_id="cell-001",
        name="Cell",
        author="Example Author",
        license_id="CC-BY-4.0",
        source="https://bioicons.com/icons/cell-001",
        local_file=icon,
        tags=["cell", "biology"],
    )
    assert len(record["sha256"]) == 64
    payload = load_asset_manifest(manifest)
    assert search_bioicons(payload, "biology")[0]["id"] == "cell-001"
    assert audit_asset_manifest(payload) == []


def test_render_spec_roundtrip_and_cli_plan_only(tmp_path: Path, capsys):
    matrix = tmp_path / "matrix.tsv"
    matrix.write_text("id\tA\tB\nA\t0\t2\nB\t1\t0\n", encoding="utf-8")
    payload = spec("pycirclize", "chord", tmp_path / "out.svg", inputs={"matrix": str(matrix)})
    spec_path = save_render_spec(payload, tmp_path / "render.yaml")
    assert load_render_spec(spec_path)["renderer_id"] == "pycirclize"
    assert main(["render", str(spec_path), "--out-dir", str(tmp_path / "plan")]) == 0
    output = capsys.readouterr().out
    parsed = json.loads(output)
    assert parsed["executed"] is False
    assert Path(parsed["plan"]).is_file()
