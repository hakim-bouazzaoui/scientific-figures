"""Tests for Fignimble, BioCartoon, Manimble, and scifig core harmonization."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
import yaml

from scifig.adapters import execute_adapter_plan, plan_adapter
from scifig.assets import register_biocartoon_asset
from scifig.cli import main as core_cli
from scifig.contract import load_contract, new_contract, save_contract
from scifig.derivatives import derive_medium, derive_powerpoint_bundle
from scifig.main_cli import main as main_cli
from scifig.manifest import audit_figure_manifest, build_figure_manifest, capture_environment
from scifig.palette import bind_palette_to_contract, canonical_palette_sha256, freeze_paper_palette
from scifig.qc import audit_pdf, sha256_file
from scifig.render_spec import load_render_spec, save_render_spec
from scifig.templates import init_template


ALL_16_COMMANDS = (
    "plan",
    "validate",
    "route",
    "palette",
    "audit",
    "render",
    "assets",
    "manifest",
    "repro-check",
    "package",
    "template",
    "set",
    "derive",
    "text",
    "pptx",
    "journal",
)


def _write_palette(path: Path, *, freeze: bool = True) -> tuple[Path, dict]:
    payload = {
        "schema_version": 1,
        "palette_id": "harmonized-v1",
        "paper_id": "paper-harm",
        "status": "draft",
        "semantic": {
            "focal": "#0F4D92",
            "accent": "#B64342",
            "neutral": "#6B7280",
        },
        "chart_roles": {"primary": "focal"},
    }
    path.write_text(yaml.safe_dump(payload, sort_keys=False), encoding="utf-8")
    if freeze:
        freeze_paper_palette(path)
        payload = yaml.safe_load(path.read_text(encoding="utf-8"))
    return path, payload


def _register_icon(tmp_path: Path, icon_path: Path, *, catalog_id: str = "BA001505") -> Path:
    icon_path.parent.mkdir(parents=True, exist_ok=True)
    icon_path.write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" width="40" height="40">'
        '<circle cx="20" cy="20" r="16" fill="#0F4D92"/></svg>',
        encoding="utf-8",
    )
    meta = tmp_path / f"{catalog_id}.meta.json"
    meta.write_text(
        json.dumps(
            {
                "id": catalog_id,
                "title": "Synthetic Cell",
                "author": "Example Artist",
                "source": "bioart",
                "source_name": "NIAID NIH BioArt",
                "license": "PD",
                "credit": "Example Artist, PD",
                "svg_url": f"https://example.org/{catalog_id}.svg",
                "url": f"https://example.org/{catalog_id}.png",
            }
        ),
        encoding="utf-8",
    )
    manifest = tmp_path / ".scifig" / "assets" / "biocartoon.json"
    register_biocartoon_asset(manifest, metadata_path=meta, local_file=icon_path, used_in=["fig1"])
    return manifest


def test_unified_cli_help_lists_all_16_commands(capsys) -> None:
    for entry in (main_cli, core_cli):
        with pytest.raises(SystemExit) as exc:
            entry(["--help"])
        assert exc.value.code == 0
        help_text = capsys.readouterr().out
        for command in ALL_16_COMMANDS:
            assert command in help_text


def test_unified_cli_preserves_subcommands_and_error_payloads(tmp_path: Path, capsys) -> None:
    assert main_cli(["template", "list", "--category", "multipanel"]) == 0
    listed = json.loads(capsys.readouterr().out)
    assert any(item["id"] == "fignimble_multipanel" for item in listed["templates"])

    assert main_cli(["journal", "list"]) == 0
    journals = json.loads(capsys.readouterr().out)
    assert isinstance(journals, dict) and journals

    code = main_cli(["template", "show", "nonexistent-template"])
    assert code == 2
    err = json.loads(capsys.readouterr().err)
    assert err["ok"] is False
    assert "nonexistent-template" in err["error"]


def test_fignimble_multipanel_template_init_and_execute(tmp_path: Path, capsys) -> None:
    pytest.importorskip("fignimble")
    out_dir = tmp_path / "fig1"
    assert (
        main_cli(
            [
                "template",
                "init",
                "fignimble_multipanel",
                "fig1",
                "--out-dir",
                str(out_dir),
                "--claim",
                "Synthetic two-panel comparison",
            ]
        )
        == 0
    )
    init_payload = json.loads(capsys.readouterr().out)
    assert Path(init_payload["figure"]).is_file()
    assert (out_dir / "panels" / "panel_a.py").is_file()
    assert (out_dir / "panels" / "panel_b.py").is_file()
    assert (out_dir / "contract.yaml").is_file()
    assert (out_dir / "render.yaml").is_file()

    fig_src = (out_dir / "fig.py").read_text(encoding="utf-8")
    assert "Figure(" in fig_src and "Row(" in fig_src and "Panel(" in fig_src and "Labels(" in fig_src

    plan_dir = tmp_path / "plan"
    assert (
        main_cli(
            [
                "render",
                str(out_dir / "render.yaml"),
                "--contract",
                str(out_dir / "contract.yaml"),
                "--out-dir",
                str(plan_dir),
                "--execute",
            ]
        )
        == 0
    )
    render_result = json.loads(capsys.readouterr().out)
    assert render_result["returncode"] == 0
    pdf = out_dir / "output.pdf"
    assert pdf.is_file() and pdf.stat().st_size > 0
    pdf_audit = audit_pdf(pdf, require_embedded_fonts=False)
    assert pdf_audit["page_count"] == 1
    assert not any(f["severity"] == "error" for f in pdf_audit["findings"])


def test_fignimble_derive_slides_and_powerpoint_bundle_render_transparent(tmp_path: Path) -> None:
    pytest.importorskip("fignimble")
    Image = pytest.importorskip("PIL.Image")

    source = init_template(
        "fignimble_multipanel",
        "fig_slides",
        tmp_path / "src_fig",
        claim="Synthetic slides derivative",
    )
    original_src = Path(source["figure"]).read_text(encoding="utf-8")

    bundle = derive_powerpoint_bundle(
        source["contract"],
        source["render_spec"],
        tmp_path / "ppt",
    )
    assert "resized_source" in bundle
    resized_py = Path(bundle["resized_source"])
    assert resized_py.is_file()
    assert resized_py.parent == (tmp_path / "ppt")
    assert Path(source["figure"]).read_text(encoding="utf-8") == original_src

    svg_spec = load_render_spec(bundle["svg_render_spec"])
    png_spec = load_render_spec(bundle["png_render_spec"])
    assert svg_spec["inputs"]["figure"] == str(resized_py)
    assert png_spec["inputs"]["figure"] == str(resized_py)
    assert svg_spec["options"]["transparent"] is True
    assert png_spec["options"]["transparent"] is True
    assert Path(png_spec["options"]["project_dir"]) == (tmp_path / "src_fig").resolve()

    svg_plan = plan_adapter(svg_spec, tmp_path / "plan_svg")
    svg_exec = execute_adapter_plan(svg_plan)
    assert svg_exec["returncode"] == 0
    assert Path(svg_spec["output"]["path"]).is_file()

    png_plan = plan_adapter(png_spec, tmp_path / "plan_png")
    png_exec = execute_adapter_plan(png_plan)
    assert png_exec["returncode"] == 0
    png_path = Path(png_spec["output"]["path"])
    assert png_path.is_file()

    info = json.loads((tmp_path / "plan_png" / "fignimble-info.json").read_text(encoding="utf-8"))
    assert info["background"] is None
    assert info["scifig"]["transparent"] is True

    with Image.open(png_path) as image:
        assert "A" in image.getbands()
        assert image.getchannel("A").getextrema()[0] == 0


def test_fignimble_derive_dynamic_expression_records_manual_review(tmp_path: Path) -> None:
    fig_dir = tmp_path / "dyn_fig"
    fig_dir.mkdir()
    fig_py = fig_dir / "fig.py"
    fig_py.write_text(
        "from fignimble import Figure\n"
        "W = 180\n"
        "fig = Figure(width=W, height=90)\n"
        "fig.text('Dynamic', x=5, y=5)\n",
        encoding="utf-8",
    )
    contract_path = save_contract(
        new_contract("fig_dyn", purpose="manuscript", claim="Dynamic layout", figure_type="multipanel"),
        fig_dir / "contract.yaml",
    )
    spec_path = save_render_spec(
        {
            "schema_version": 1,
            "renderer_id": "fignimble",
            "figure_type": "multipanel",
            "inputs": {"script": str(fig_py)},
            "output": {"path": str(fig_dir / "fig.pdf"), "dpi": 600},
            "options": {},
        },
        fig_dir / "render.yaml",
    )

    result = derive_medium(contract_path, spec_path, tmp_path / "slides_dyn", purpose="slides")
    assert "manual_review" in result
    assert "resized_source" not in result
    derived_spec = load_render_spec(result["render_spec"])
    assert any("manual_review" in note for note in derived_spec.get("notes", []))
    assert derived_spec["provenance"]["manual_review"]["required"] is True
    assert derived_spec["inputs"]["script"] == str(fig_py)

    # Confirm inputs.script alias also works in Fignimble adapter planning.
    plan = plan_adapter(load_render_spec(spec_path), tmp_path / "plan_alias")
    assert plan["renderer_id"] == "fignimble"


def test_fignimble_palette_from_contract_and_override(tmp_path: Path, capsys) -> None:
    pytest.importorskip("fignimble")
    fig_dir = tmp_path / "fig_pal"
    scaffold = init_template("fignimble_multipanel", "fig_pal", fig_dir, claim="Palette binding")
    palette_path, palette = _write_palette(fig_dir / "paper-palette.yaml", freeze=True)
    expected_sha = canonical_palette_sha256(palette)

    contract = bind_palette_to_contract(
        palette,
        load_contract(scaffold["contract"]),
        palette_reference="paper-palette.yaml",
    )
    save_contract(contract, scaffold["contract"])

    plan_dir = tmp_path / "plan_pal"
    assert (
        main_cli(
            [
                "render",
                scaffold["render_spec"],
                "--contract",
                scaffold["contract"],
                "--out-dir",
                str(plan_dir),
                "--execute",
            ]
        )
        == 0
    )
    res = json.loads(capsys.readouterr().out)
    assert res["returncode"] == 0
    info = json.loads((plan_dir / "fignimble-info.json").read_text(encoding="utf-8"))
    assert info["style"]["palette"] == [
        ["focal", "#0F4D92"],
        ["accent", "#B64342"],
        ["neutral", "#6B7280"],
    ]
    assert info["scifig"]["palette_id"] == "harmonized-v1"
    assert info["scifig"]["palette_sha256"] == expected_sha

    # Explicit style_overrides.palette overrides paper-palette.yaml while keeping provenance.
    spec = load_render_spec(scaffold["render_spec"])
    spec["options"]["palette_path"] = str(palette_path)
    spec["options"]["style_overrides"] = {"palette": ["#112233", "#445566"]}
    spec["output"]["path"] = str(tmp_path / "override.pdf")
    override_plan_dir = tmp_path / "plan_override"
    plan = plan_adapter(spec, override_plan_dir)
    exec_res = execute_adapter_plan(plan)
    assert exec_res["returncode"] == 0
    override_info = json.loads((override_plan_dir / "fignimble-info.json").read_text(encoding="utf-8"))
    assert override_info["style"]["palette"] == [["0", "#112233"], ["1", "#445566"]]
    assert override_info["scifig"]["palette_id"] == "harmonized-v1"
    assert override_info["scifig"]["palette_sha256"] == expected_sha

    # Project-root palette resolution when contract lives in a nested figures/ subdir.
    nested_root = tmp_path / "proj_root"
    nested_fig = nested_root / "figures" / "fig2"
    nested_scaffold = init_template("fignimble_multipanel", "fig2", nested_fig, claim="Root palette")
    root_pal_path, root_pal = _write_palette(nested_root / "paper-palette.yaml", freeze=True)
    nested_contract = bind_palette_to_contract(
        root_pal,
        load_contract(nested_scaffold["contract"]),
        palette_reference="paper-palette.yaml",
    )
    save_contract(nested_contract, nested_scaffold["contract"])
    nested_plan = tmp_path / "plan_nested_pal"
    assert (
        main_cli(
            [
                "render",
                nested_scaffold["render_spec"],
                "--contract",
                nested_scaffold["contract"],
                "--out-dir",
                str(nested_plan),
            ]
        )
        == 0
    )
    nested_out = json.loads(capsys.readouterr().out)
    assert nested_out["analysis"]["palette"]["path"] == str(root_pal_path.resolve())
    assert nested_out["analysis"]["palette"]["palette_sha256"] == canonical_palette_sha256(root_pal)


def test_capture_environment_includes_fignimble_and_biocartoon() -> None:
    env = capture_environment()
    assert "fignimble" in env["packages"]
    assert "biocartoon" in env["packages"]


def test_fignimble_manifest_autocollects_files_and_audits_biocartoon(tmp_path: Path, capsys) -> None:
    pytest.importorskip("fignimble")
    reg_icon = tmp_path / "assets" / "biocartoon" / "BA001505.svg"
    _register_icon(tmp_path, reg_icon, catalog_id="BA001505")
    unreg_icon = tmp_path / "assets" / "biocartoon" / "untracked.svg"
    unreg_icon.write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" width="40" height="40"><rect width="30" height="30" fill="#B64342"/></svg>',
        encoding="utf-8",
    )

    fig_dir = tmp_path / "figures" / "fig1"
    panels_dir = fig_dir / "panels"
    panels_dir.mkdir(parents=True)
    panel_a = panels_dir / "panel_a.py"
    panel_a.write_text("def draw(fig):\n    ax = fig.add_subplot()\n    ax.plot([0, 1], [0, 1])\n", encoding="utf-8")

    # 1) Figure with one registered + one unregistered BioCartoon asset -> warning
    fig_warn = fig_dir / "fig_warn.py"
    fig_warn.write_text(
        "from fignimble import Figure, Style\n"
        "fig = Figure(width=180, height=70, style=Style(font='DejaVu Sans', size=8))\n"
        "fig.panel('panels/panel_a.py', x=5, y=5, w=55, h=55)\n"
        f"fig.image('{reg_icon}', x=68, y=5, w=45, h=45)\n"
        f"fig.image('{unreg_icon}', x=120, y=5, w=45, h=45)\n",
        encoding="utf-8",
    )
    contract_path = save_contract(
        new_contract("fig_bc", purpose="manuscript", claim="Icon audit", figure_type="multipanel"),
        fig_dir / "contract.yaml",
    )
    out_pdf = fig_dir / "fig_warn.pdf"
    spec_path = save_render_spec(
        {
            "schema_version": 1,
            "renderer_id": "fignimble",
            "figure_type": "multipanel",
            "inputs": {"figure": str(fig_warn)},
            "output": {"path": str(out_pdf), "dpi": 300},
            "options": {},
        },
        fig_dir / "render.yaml",
    )
    plan_dir = tmp_path / "plan_warn"
    assert main_cli(["render", str(spec_path), "--out-dir", str(plan_dir), "--execute"]) == 0
    capsys.readouterr()

    manifest_path = tmp_path / "manifest_warn.json"
    assert (
        main_cli(
            [
                "manifest",
                str(contract_path),
                "--renderer",
                "fignimble",
                "--output",
                str(out_pdf),
                "--fignimble-report",
                str(plan_dir / "adapter-plan.json"),
                "--project-root",
                str(tmp_path),
                "--write",
                str(manifest_path),
            ]
        )
        == 0
    )
    capsys.readouterr()
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    code_paths = {item["path"] for item in manifest["files"]["code"]}
    input_paths = {item["path"] for item in manifest["files"]["inputs"]}
    assert "figures/fig1/fig_warn.py" in code_paths
    assert "figures/fig1/panels/panel_a.py" in code_paths
    assert "assets/biocartoon/BA001505.svg" in input_paths
    assert "assets/biocartoon/untracked.svg" in input_paths
    assert manifest["biocartoon_audit"]["status"] == "warning"
    assert len(manifest["biocartoon_audit"]["registered"]) == 1
    assert manifest["biocartoon_audit"]["registered"][0]["id"] == "biocartoon:BA001505"
    assert manifest["biocartoon_audit"]["unregistered"] == ["assets/biocartoon/untracked.svg"]
    assert audit_figure_manifest(manifest, project_root=tmp_path) == []

    # 2) Figure with ONLY registered BioCartoon asset -> ok
    fig_ok = fig_dir / "fig_ok.py"
    fig_ok.write_text(
        "from fignimble import Figure, Style\n"
        "fig = Figure(width=140, height=70, style=Style(font='DejaVu Sans', size=8))\n"
        "fig.panel('panels/panel_a.py', x=5, y=5, w=60, h=55)\n"
        f"fig.image('{reg_icon}', x=75, y=5, w=50, h=50)\n",
        encoding="utf-8",
    )
    plan_ok = plan_adapter(
        {
            "renderer_id": "fignimble",
            "figure_type": "multipanel",
            "inputs": {"figure": str(fig_ok)},
            "output": {"path": str(fig_dir / "fig_ok.pdf"), "dpi": 300},
        },
        tmp_path / "plan_ok",
    )
    assert execute_adapter_plan(plan_ok)["returncode"] == 0
    manifest_ok = build_figure_manifest(
        contract_path,
        renderer_id="fignimble",
        output_files=[fig_dir / "fig_ok.pdf"],
        project_root=tmp_path,
        fignimble_report=tmp_path / "plan_ok" / "fignimble-info.json",
    )
    assert manifest_ok["biocartoon_audit"]["status"] == "ok"
    assert manifest_ok["biocartoon_audit"]["unregistered"] == []
    assert manifest_ok["biocartoon_audit"]["registered"][0]["sha256_match"] is True


def test_fignimble_runner_cleans_new_local_cache_and_preserves_existing(tmp_path: Path) -> None:
    pytest.importorskip("fignimble")
    from scifig.fignimble_runner import run

    proj = tmp_path / "proj"
    proj.mkdir()
    panel = proj / "cached_panel.py"
    panel.write_text(
        "from fignimble import cached\n\n"
        "@cached()\n"
        "def compute():\n"
        "    return [0, 1, 2]\n\n"
        "def draw(fig):\n"
        "    ys = compute()\n"
        "    ax = fig.add_subplot()\n"
        "    ax.plot(ys, ys)\n",
        encoding="utf-8",
    )
    fig_py = proj / "fig.py"
    fig_py.write_text(
        "from fignimble import Figure, Style\n"
        "fig = Figure(width=90, height=60, style=Style(font='DejaVu Sans', size=8))\n"
        "fig.panel('cached_panel.py', x=5, y=5, w=80, h=48)\n",
        encoding="utf-8",
    )

    # Case 1: .fignimble does not exist before run -> cleaned up after run.
    assert not (proj / ".fignimble").exists()
    run(
        {
            "source": str(fig_py),
            "output": str(proj / "out1.pdf"),
            "dpi": 300,
            "dark": False,
            "strict": False,
            "report": str(tmp_path / "info1.json"),
            "geometry": str(tmp_path / "geom1.json"),
        }
    )
    assert not (proj / ".fignimble").exists()

    # Case 2: .fignimble already exists -> preserved after run.
    sentinel = proj / ".fignimble" / "keep.txt"
    sentinel.parent.mkdir(parents=True)
    sentinel.write_text("keep", encoding="utf-8")
    run(
        {
            "source": str(fig_py),
            "output": str(proj / "out2.pdf"),
            "dpi": 300,
            "dark": False,
            "strict": False,
            "report": str(tmp_path / "info2.json"),
            "geometry": str(tmp_path / "geom2.json"),
        }
    )
    assert sentinel.is_file() and sentinel.read_text(encoding="utf-8") == "keep"


def test_manimble_handoff_links_shared_palette_and_biocartoon_provenance(tmp_path: Path) -> None:
    palette_path, palette = _write_palette(tmp_path / "paper-palette.yaml", freeze=True)
    bc_manifest = _register_icon(tmp_path, tmp_path / "assets" / "biocartoon" / "BA001505.svg")
    deck_dir = tmp_path / "decks" / "talk"
    deck_dir.mkdir(parents=True)
    (deck_dir / "slide.py").write_text("# synthetic manim slide\n", encoding="utf-8")

    plan = plan_adapter(
        {
            "schema_version": 1,
            "renderer_id": "manimble",
            "figure_type": "animated-scientific-presentation",
            "inputs": {"deck": str(deck_dir)},
            "output": {"path": str(tmp_path / "talk.pptx")},
            "options": {"scientific_goal": "Present unified figure deck"},
        },
        tmp_path / "manimble_plan",
    )
    handoff = yaml.safe_load(Path(plan["generated_files"][0]).read_text(encoding="utf-8"))
    shared = handoff["shared_provenance"]
    assert shared["paper_palette"]["path"] == str(palette_path.resolve())
    assert shared["paper_palette"]["palette_id"] == "harmonized-v1"
    assert shared["paper_palette"]["sha256"] == canonical_palette_sha256(palette)
    assert shared["biocartoon_manifest"]["path"] == str(bc_manifest.resolve())
    assert shared["biocartoon_manifest"]["asset_count"] == 1
    assert shared["biocartoon_manifest"]["asset_ids"] == ["biocartoon:BA001505"]
    assert shared["biocartoon_manifest"]["sha256"] == sha256_file(bc_manifest)
