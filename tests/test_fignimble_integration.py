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


def test_matplotlib_and_pycirclize_adapters_use_sys_executable(tmp_path):
    import sys

    tsv = tmp_path / "roc.tsv"
    tsv.write_text("y_true\tscore\n0\t0.1\n1\t0.9\n", encoding="utf-8")
    mpl_plan = plan_adapter(
        {
            "renderer_id": "matplotlib",
            "figure_type": "roc",
            "inputs": {"data": str(tsv)},
            "output": {"path": str(tmp_path / "roc.pdf")},
            "options": {"template_id": "roc"},
        },
        tmp_path / "mpl_plan",
    )
    assert mpl_plan["command"][0] == sys.executable

    mat = tmp_path / "mat.tsv"
    mat.write_text("A\tB\nA\t1\t2\nB\t2\t1\n", encoding="utf-8")
    circ_plan = plan_adapter(
        {
            "renderer_id": "pycirclize",
            "figure_type": "chord",
            "inputs": {"matrix": str(mat)},
            "output": {"path": str(tmp_path / "chord.pdf")},
        },
        tmp_path / "circ_plan",
    )
    assert circ_plan["command"][0] == sys.executable


def test_verified_profile_font_size_override_and_clears_old_journal(tmp_path):
    pytest.importorskip("fignimble")
    import pymupdf
    from scifig.fignimble_runner import run

    panel = tmp_path / "panel.py"
    panel.write_text("def draw(fig):\n    ax = fig.add_subplot()\n    ax.plot([0, 1], [0, 1])\n", encoding="utf-8")
    src = tmp_path / "fig.py"
    src.write_text(
        "from fignimble import Figure, Style, Labels\n"
        "fig = Figure(width=90, height=60, style=Style(journal='nature', font='DejaVu Sans', size=11, "
        "labels=Labels(case='lower', format='{})'), rc={'font.size': 14}))\n"
        f"fig.panel('{panel}', x=5, y=6, w=80, h=48)\n",
        encoding="utf-8",
    )
    profile = {
        "schema_version": 1,
        "journal": "Journal of Synthetic Oncology",
        "status": "verified",
        "accessed_at": "2026-11-24",
        "sources": ["https://example.org/guide"],
        "requirements": {
            "font": "DejaVu Sans",
            "font_size": 9,
            "min_font": 6,
            "linewidth": 1.1,
            "labels": {"case": "upper", "weight": "bold", "size": 9, "format": "[{}]"},
        },
    }
    out_pdf = tmp_path / "out.pdf"
    info = run(
        {
            "source": str(src),
            "output": str(out_pdf),
            "dpi": 300,
            "dark": False,
            "strict": False,
            "report": str(tmp_path / "info.json"),
            "geometry": str(tmp_path / "geom.json"),
            "journal": None,
            "journal_profile": profile,
            "style_overrides": {},
        }
    )
    assert info["journal"] is None
    assert info["scifig"]["style_overrides"]["size"] == 9
    assert "font_size" not in info["scifig"]["style_overrides"]
    with pymupdf.open(out_pdf) as doc:
        words = [w[4] for w in doc[0].get_text("words")]
    assert "[A]" in words


def test_failing_panel_and_strict_preflight_preserve_existing_output(tmp_path):
    pytest.importorskip("fignimble")
    from PIL import Image
    from scifig.fignimble_runner import run

    bad_panel = tmp_path / "bad_panel.py"
    bad_panel.write_text("def draw(fig):\n    raise RuntimeError('boom')\n", encoding="utf-8")
    src = tmp_path / "fig_fail.py"
    src.write_text(
        f"from fignimble import Figure\nfig = Figure(width=90, height=60)\nfig.panel('{bad_panel}', x=5, y=5, w=80, h=50)\n",
        encoding="utf-8",
    )
    sentinel = tmp_path / "fig_fail.pdf"
    sentinel.write_bytes(b"SENTINEL_PDF")
    with pytest.raises(RuntimeError, match="Fignimble figure/panel failed"):
        run(
            {
                "source": str(src),
                "output": str(sentinel),
                "dpi": 300,
                "dark": False,
                "strict": False,
                "report": str(tmp_path / "info_fail.json"),
                "geometry": str(tmp_path / "geom_fail.json"),
            }
        )
    assert sentinel.read_bytes() == b"SENTINEL_PDF"

    lo_png = tmp_path / "low.png"
    Image.new("RGB", (60, 40), color=(20, 40, 80)).save(lo_png)
    src_low = tmp_path / "fig_low.py"
    src_low.write_text(
        "from fignimble import Figure, Style\n"
        f"fig = Figure(width=90, height=60, style=Style(font='DejaVu Sans', min_dpi=300))\n"
        f"fig.image('{lo_png}', x=5, y=5, w=80, h=50)\n",
        encoding="utf-8",
    )
    strict_out = tmp_path / "strict.pdf"
    with pytest.raises(RuntimeError, match="preflight failed"):
        run(
            {
                "source": str(src_low),
                "output": str(strict_out),
                "dpi": 300,
                "dark": False,
                "strict": True,
                "report": str(tmp_path / "info_low.json"),
                "geometry": str(tmp_path / "geom_low.json"),
            }
        )
    assert not strict_out.exists()


def test_fignimble_spaces_unicode_and_resize_clamping(tmp_path):
    pytest.importorskip("fignimble")
    from scifig.fignimble_resize import write_resized_source
    from scifig.fignimble_runner import run

    sub = tmp_path / "dossier test éà"
    sub.mkdir()
    panel = sub / "panneau éà.py"
    panel.write_text("def draw(fig):\n    ax = fig.add_subplot()\n    ax.plot([0, 1], [1, 2])\n", encoding="utf-8")
    src = sub / "fig test éà.py"
    src.write_text(
        "from fignimble import Figure, Style, Panel\n"
        "fig = Figure(width=180, height=120, style=Style(font='DejaVu Sans', size=8))\n"
        "fig.panel('panneau éà.py', x=10, y=10, w=80, h=50)\n"
        "fig.text('50 µm ± 2 ¤ † é', x=12, y=75, size=8)\n"
        "fig.inset(Panel('panneau éà.py'), within='p1', x=0.55, y=0.05, w=0.4, h=0.4)\n"
        "fig.scalebar('img', length=50, unit='µm', pixel_size=0.5, size=8)\n",
        encoding="utf-8",
    )
    resized = sub / "fig test éà_npj.py"
    res = write_resized_source(src, resized, 180, max_height_mm=90)
    assert res["derived_mm"] == [135.0, 90.0]
    text = resized.read_text(encoding="utf-8")
    assert "x=7.5, y=7.5, w=60, h=37.5" in text
    assert "size=8" in text
    assert "50 µm ± 2 ¤ † é" in text

    simple_src = sub / "fig simple éà.py"
    simple_src.write_text(
        "from fignimble import Figure, Style\n"
        "fig = Figure(width=90, height=60, style=Style(font='DejaVu Sans', size=8))\n"
        "fig.panel('panneau éà.py', x=5, y=5, w=80, h=48)\n",
        encoding="utf-8",
    )
    out_pdf = sub / "sortie éà.pdf"
    run(
        {
            "source": str(simple_src),
            "output": str(out_pdf),
            "dpi": 300,
            "dark": False,
            "strict": False,
            "report": str(sub / "info.json"),
            "geometry": str(sub / "geom.json"),
        }
    )
    assert out_pdf.is_file() and out_pdf.stat().st_size > 0


def test_geometry_excludes_rotated_panels():
    info = {
        "size": [100, 100],
        "elements": [
            {"oid": "0", "kind": "panel", "box": [10, 10, 30, 30], "margins": [2, 2, 2, 2], "props": {"rotation": 15, "name": "rot"}},
        ],
    }
    g = geometry_from_info(info)
    assert "rot" not in g["plot_boxes_pt"]
    assert "rot" in g["unmeasured_plot_areas"]
