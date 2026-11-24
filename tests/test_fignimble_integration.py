import json
from pathlib import Path

import pytest

from scifig.adapters import plan_adapter
from scifig.fignimble_journals import resolve_journal_preset
from scifig.fignimble_runner import geometry_from_info
from scifig.registry import route_renderer


def test_priority_and_fallback():
    assert route_renderer("multipanel")["selected"]["id"] == "fignimble"
    assert route_renderer("multipanel", preferred="matplotlib")["selected"]["id"] == "matplotlib"
    assert route_renderer("roc")["selected"]["id"] == "matplotlib"
    assert route_renderer("oncoprint")["selected"]["id"] == "complexheatmap"


def test_npj_preset_shape_and_status():
    p = resolve_journal_preset("npj Genomic Medicine")
    assert p["status"] == "estimated"
    assert p["documented_guidance"]["requirements"]["multipanel_single_page"] is True
    assert p["preset"]["labels"]["format"] == "{})"
    assert set(p["preset"]["dpi"]) == {"photo", "combination", "line"}
    assert resolve_journal_preset("npj oncology")["key"] == "npj-precision-oncology"
    with pytest.raises(KeyError):
        resolve_journal_preset("imaginary journal")


def test_plan_no_source_mutation(tmp_path):
    src = tmp_path / "fig.py"
    src.write_text("# source\n")
    plan = plan_adapter({"renderer_id": "fignimble", "figure_type": "multipanel",
                         "inputs": {"figure": str(src)}, "output": {"path": str(tmp_path / "fig.pdf")}}, tmp_path / "plan")
    assert not plan["executed"]
    assert src.read_text() == "# source\n"
    assert not (tmp_path / "fig.pdf").exists()
    assert json.loads(Path(plan["generated_files"][0]).read_text())["source"] == str(src)


def test_geometry_uses_plot_margins_not_outer_box():
    info = {"size": [100, 100], "elements": [
        {"oid": "0", "kind": "panel", "box": [10, 20, 30, 40], "margins": [2, 3, 4, 5], "props": {}},
        {"oid": "1", "kind": "image", "box": [50, 20, 30, 40], "props": {}}]}
    g = geometry_from_info(info, {"0": "a", "1": "b"})
    assert g["plot_boxes_pt"]["a"] == pytest.approx([12*72/25.4,45*72/25.4,36*72/25.4,77*72/25.4])
    assert "b" not in g["plot_boxes_pt"]


def test_optional_native_smoke(tmp_path):
    pytest.importorskip("fignimble")
    from scifig.fignimble_runner import run
    src = tmp_path / "fig.py"
    src.write_text("from fignimble import Figure, Style\nfig = Figure(width=80,height=60,style=Style(font='DejaVu Sans'))\nfig.text('Synthetic',x=5,y=5)\n")
    cfg = {"source": str(src), "output": str(tmp_path/"fig.pdf"), "dpi": 300, "dark": False, "strict": False,
           "report": str(tmp_path/"info.json"), "geometry": str(tmp_path/"geometry.json")}
    run(cfg)
    assert (tmp_path/"fig.pdf").stat().st_size > 0


def test_set_adapt_missing_spec_is_not_silent(tmp_path):
    from scifig.journal_derivatives import derive_journal_set
    manifest = tmp_path / "set.json"
    manifest.write_text(json.dumps({"schema_version": 1, "set_id": "paper", "figures": [{"figure_id": "fig1", "contract": "fig1/contract.yaml"}]}))
    out = tmp_path / "derived"
    report = derive_journal_set(manifest, "npj Genomic Medicine", out, root=tmp_path)
    assert report["planned"] == 0
    assert report["findings"][0]["status"] == "manual-review"
    assert not (out/"figure-set.json").exists()
    with pytest.raises(ValueError):
        derive_journal_set(manifest, "npj Genomic Medicine", out, root=tmp_path)


def test_literal_resize_is_non_destructive(tmp_path):
    from scifig.fignimble_resize import write_resized_source, resize_literal_source
    source = "from fignimble import Figure\nfig = Figure(width=180, height=100)\nfig.panel('p.py', x=10, y=20, w=80, h=60)\nfig.text('µm', x=20, y=90, size=8)\n"
    src = tmp_path/"fig.py"
    src.write_text(source)
    dst = tmp_path/"fig_new.py"
    result = write_resized_source(src, dst, 90)
    assert result["derived_mm"] == [90, 50]
    assert "x=5, y=10, w=40, h=30" in dst.read_text()
    assert "size=8" in dst.read_text()
    assert src.read_text() == source
    with pytest.raises(FileExistsError):
        write_resized_source(src, dst, 90)
    with pytest.raises(ValueError):
        resize_literal_source(source.replace("x=10", "x=variable"), 90)


def test_set_adapt_updates_target_without_mutating_original(tmp_path):
    from scifig.journal_derivatives import derive_journal_set
    from scifig.contract import save_contract, load_contract
    from scifig.render_spec import save_render_spec
    original = {"schema_version": 1, "figure_id": "fig1", "purpose": "manuscript",
                "claim": {"main": "Synthetic test"}, "target": {"journal": "Nature"},
                "renderer": {"figure_type": "multipanel", "selected": "fignimble"}, "outputs": ["pdf"]}
    cp = save_contract(original, tmp_path/"fig1"/"contract.yaml")
    source = tmp_path/"native.py"
    source.write_text("# native figure source\n")
    save_render_spec({"schema_version": 1, "renderer_id": "fignimble", "figure_type": "multipanel",
                      "inputs": {"figure": str(source)}, "output": {"path": "original.pdf"}}, tmp_path/"fig1"/"render.yaml")
    manifest = tmp_path/"set.json"
    manifest.write_text(json.dumps({"schema_version": 1, "set_id": "paper", "figures": [{"figure_id": "fig1", "contract": str(cp)}]}))
    report = derive_journal_set(manifest, "npj Genomic Medicine", tmp_path/"derived", root=tmp_path)
    assert report["planned"] == 1
    derived = load_contract(tmp_path/"derived"/"fig1"/"contract.yaml")
    assert derived["target"]["journal"] == "npj Genomic Medicine"
    assert derived["target"]["journal_profile_status"] == "estimated"
    assert derived["claim"] == original["claim"]
    assert load_contract(cp)["target"]["journal"] == "Nature"
