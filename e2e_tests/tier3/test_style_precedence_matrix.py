"""Tier 3 E2E Pairwise Matrix — Style Precedence (`domain_profile: biomedical` x Medium x Journal x Palette x Overrides)."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import pytest

from e2e_tests.fixtures_data import write_json, write_tsv
from e2e_tests.helpers import (
    assert_qc_clean,
    assert_valid_pdf,
    assert_valid_svg,
    run_scifig_cli,
)

pytestmark = [pytest.mark.e2e, pytest.mark.tier3]


def _write_fignimble_precedence_bundle(
    tmp_path: Path,
    *,
    probe_json: Path | None = None,
) -> dict[str, Path]:
    """Create native Fignimble source, panel, frozen palette, verified journal profile, contract & render spec."""
    import yaml

    from scifig.contract import new_contract, save_contract
    from scifig.render_spec import save_render_spec

    panel_py = tmp_path / "panel_bio.py"
    probe_code = ""
    if probe_json is not None:
        probe_code = (
            "    import json as _json\n"
            "    from pathlib import Path as _Path\n"
            "    import matplotlib as _mpl\n"
            f"    _Path({str(probe_json)!r}).write_text(_json.dumps({{\n"
            "        'xtick.direction': _mpl.rcParams['xtick.direction'],\n"
            "        'ytick.direction': _mpl.rcParams['ytick.direction'],\n"
            "        'axes.spines.top': _mpl.rcParams['axes.spines.top'],\n"
            "        'axes.spines.right': _mpl.rcParams['axes.spines.right'],\n"
            "        'font.size': float(_mpl.rcParams['font.size']),\n"
            "    }}), encoding='utf-8')\n"
        )
    panel_py.write_text(
        "def draw(fig):\n"
        + probe_code
        + "    ax = fig.add_subplot(111)\n"
        "    ax.bar([0, 1], [4.2, 7.8])\n"
        "    ax.set_xticks([0, 1])\n"
        "    ax.set_xticklabels(['Control', 'Treatment'])\n"
        "    ax.set_ylabel('Response (AU)')\n",
        encoding="utf-8",
    )

    source_py = tmp_path / "native_fig.py"
    source_py.write_text(
        "from fignimble import Figure, Style\n"
        "fig = Figure(width=120, height=80, style=Style(font='DejaVu Sans', size=10))\n"
        f"fig.panel({str(panel_py)!r}, x=8, y=8, w=104, h=64)\n",
        encoding="utf-8",
    )

    palette_path = tmp_path / "paper-palette.yaml"
    palette_payload = {
        "schema_version": 1,
        "palette_id": "biomed-precedence-v1",
        "paper_id": "paper-biomed-001",
        "status": "frozen",
        "semantic": {
            "primary": "#123456",
            "comparator": "#B24745",
            "neutral": "#6F6F6F",
        },
    }
    palette_path.write_text(yaml.safe_dump(palette_payload, sort_keys=False), encoding="utf-8")

    journal_profile_path = tmp_path / "npj-genomic-medicine-verified.json"
    journal_profile_payload = {
        "schema_version": 1,
        "journal": "npj Genomic Medicine",
        "status": "verified",
        "accessed_at": "2026-12-03",
        "sources": ["https://www.nature.com/npjgenmed/authors/submission-guidelines"],
        "requirements": {
            "font": "DejaVu Sans",
            "font_size": 8,
            "min_font": 6,
            "linewidth": 0.9,
            "dpi": {"photo": 300, "combination": 600, "line": 1000},
        },
    }
    write_json(journal_profile_path, journal_profile_payload)

    contract = new_contract(
        "fig_biomed_precedence",
        purpose="manuscript",
        claim="Biomedical domain profile respects journal, palette, and explicit rc overrides.",
        figure_type="multipanel",
        outputs=["pdf"],
    )
    contract["renderer"]["selected"] = "fignimble"
    contract["target"]["journal"] = "npj Genomic Medicine"
    contract["target"]["journal_profile_status"] = "verified"
    contract["style"]["domain_profile"] = "biomedical"
    contract["style"]["paper_palette"] = str(palette_path)
    contract["style"]["paper_palette_id"] = "biomed-precedence-v1"
    contract_path = save_contract(contract, tmp_path / "contract.yaml")

    out_pdf = tmp_path / "precedence_out.pdf"
    render_spec = {
        "schema_version": 1,
        "renderer_id": "fignimble",
        "figure_type": "multipanel",
        "inputs": {"figure": str(source_py)},
        "output": {
            "path": str(out_pdf),
            "width_in": round(120.0 / 25.4, 6),
            "height_in": round(80.0 / 25.4, 6),
            "dpi": 300,
        },
        "options": {
            "journal": "npj Genomic Medicine",
            "journal_profile": str(journal_profile_path),
            "palette_path": str(palette_path),
            "style_overrides": {"rc": {"xtick.direction": "in"}},
        },
    }
    spec_path = save_render_spec(render_spec, tmp_path / "render.yaml")

    return {
        "panel_py": panel_py,
        "source_py": source_py,
        "palette_path": palette_path,
        "journal_profile_path": journal_profile_path,
        "contract_path": contract_path,
        "spec_path": spec_path,
        "out_pdf": out_pdf,
    }


def _collect_nested_keys_and_hex(obj: Any) -> tuple[set[str], list[str]]:
    keys: set[str] = set()
    hex_vals: list[str] = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            keys.add(str(k))
            sub_k, sub_h = _collect_nested_keys_and_hex(v)
            keys.update(sub_k)
            hex_vals.extend(sub_h)
    elif isinstance(obj, list):
        for item in obj:
            sub_k, sub_h = _collect_nested_keys_and_hex(item)
            keys.update(sub_k)
            hex_vals.extend(sub_h)
    elif isinstance(obj, str) and re.fullmatch(r"#[0-9A-Fa-f]{6}", obj.strip()):
        hex_vals.append(obj.strip())
    return keys, hex_vals


def test_domain_profile_biomedical_loads_and_applies_without_locking_dimensions() -> None:
    """Biomedical YAML loads cleanly, sets outward ticks/open spines, never locks canvas or palette."""
    import matplotlib as mpl

    from scifig.resource_loader import load_domain_profile
    from scifig.style import FigureStyle, apply_publication_style

    profile = load_domain_profile("biomedical")
    assert isinstance(profile, dict)
    assert profile.get("schema_version") == 1
    assert any(
        "biomedical" in str(profile.get(k, "")).lower()
        for k in ("profile_id", "domain_profile", "domain", "name")
    ), f"Biomedical profile missing expected biomedical identifier: {profile!r}"

    # Must NEVER lock physical canvas dimensions or semantic hex palettes
    all_keys, hex_colors = _collect_nested_keys_and_hex(profile)
    for forbidden_key in ("width_in", "height_in", "width_mm", "height_mm", "semantic"):
        assert forbidden_key not in all_keys, (
            f"Biomedical domain profile must not lock {forbidden_key!r}: {profile!r}"
        )
    # Neutral grayscale line/edge hex (e.g. #000000/#222222) is acceptable, but no multi-color semantic palette
    non_neutral_hex = [
        h for h in hex_colors
        if not (h[1:3].lower() == h[3:5].lower() == h[5:7].lower())
    ]
    assert not non_neutral_hex, (
        f"Biomedical domain profile must not lock chromatic palette colors: {non_neutral_hex!r}"
    )

    # Pre-set opposing rcParams to prove biomedical actively sets outward ticks & open spines
    # while letting caller FigureStyle font_size win.
    mpl.rcParams["xtick.direction"] = "in"
    mpl.rcParams["ytick.direction"] = "in"
    mpl.rcParams["axes.spines.top"] = True
    mpl.rcParams["axes.spines.right"] = True

    apply_publication_style(FigureStyle(font_size=10.5), domain_profile="biomedical")
    assert mpl.rcParams["xtick.direction"] == "out"
    assert mpl.rcParams["ytick.direction"] == "out"
    assert mpl.rcParams["axes.spines.top"] is False
    assert mpl.rcParams["axes.spines.right"] is False
    assert mpl.rcParams["font.size"] == pytest.approx(10.5)

    # Unknown domain profile MUST fail loudly
    with pytest.raises((KeyError, ValueError, FileNotFoundError)):
        load_domain_profile("nonexistent_domain_profile_xyz")


def test_biomedical_x_medium_profile_precedence_via_matplotlib_adapter(tmp_path: Path) -> None:
    """Biomedical domain_profile x manuscript/slides medium profiles via derive + render --execute."""
    from scifig.contract import load_contract, new_contract, save_contract
    from scifig.qc import audit_pdf
    from scifig.render_spec import load_render_spec, save_render_spec

    data_tsv = write_tsv(
        tmp_path / "box_data.tsv",
        ["group", "value"],
        [
            ("Control", 4.1),
            ("Control", 4.8),
            ("Control", 5.2),
            ("Control", 5.5),
            ("Drug", 8.0),
            ("Drug", 8.6),
            ("Drug", 9.1),
            ("Drug", 9.7),
        ],
    )
    contract = new_contract(
        "fig_biomed_medium",
        purpose="manuscript",
        claim="Biomedical domain conventions combine cleanly with medium profiles.",
        figure_type="distribution-box",
        outputs=["pdf", "svg"],
    )
    contract["renderer"]["selected"] = "matplotlib"
    contract["style"]["domain_profile"] = "biomedical"
    contract_path = save_contract(contract, tmp_path / "contract.yaml")

    base_spec = {
        "schema_version": 1,
        "renderer_id": "matplotlib",
        "figure_type": "distribution-box",
        "inputs": {"data": str(data_tsv)},
        "output": {
            "path": str(tmp_path / "base.pdf"),
            "width_in": 6.0,
            "height_in": 4.0,
            "dpi": 300,
        },
        "options": {"template_id": "distribution-box"},
    }
    base_spec_path = save_render_spec(base_spec, tmp_path / "render.yaml")

    # 1. Derive & execute manuscript (explicit 5.0 x 3.5 in)
    ms_dir = tmp_path / "derived_manuscript"
    ms_derived = run_scifig_cli(
        [
            "derive",
            str(contract_path),
            str(base_spec_path),
            "--purpose",
            "manuscript",
            "--out-dir",
            str(ms_dir),
            "--width-in",
            "5.0",
            "--height-in",
            "3.5",
        ],
        cwd=tmp_path,
    ).assert_ok()
    ms_contract = load_contract(ms_derived["contract"])
    assert ms_contract["style"]["domain_profile"] == "biomedical"

    ms_plan_dir = tmp_path / "plan_manuscript"
    run_scifig_cli(
        [
            "render",
            ms_derived["render_spec"],
            "--contract",
            ms_derived["contract"],
            "--out-dir",
            str(ms_plan_dir),
            "--execute",
            "--cwd",
            str(tmp_path),
        ],
        cwd=tmp_path,
    ).assert_ok()

    ms_script = ms_plan_dir / "render_matplotlib_template.py"
    assert ms_script.is_file()
    ms_script_txt = ms_script.read_text(encoding="utf-8")
    assert "biomedical" in ms_script_txt or "domain_profile" in ms_script_txt

    ms_pdf = ms_dir / "figure.pdf"
    assert_valid_pdf(ms_pdf)
    assert_qc_clean(ms_pdf, allow_warnings=True)
    ms_report = audit_pdf(ms_pdf)
    assert float(ms_report["width_mm"]) == pytest.approx(5.0 * 25.4, abs=3.0)
    assert float(ms_report["height_mm"]) == pytest.approx(3.5 * 25.4, abs=3.0)

    # 2. Derive & execute slides (transparent SVG, font_size > 16)
    sl_dir = tmp_path / "derived_slides"
    sl_derived = run_scifig_cli(
        [
            "derive",
            str(contract_path),
            str(base_spec_path),
            "--purpose",
            "slides",
            "--out-dir",
            str(sl_dir),
        ],
        cwd=tmp_path,
    ).assert_ok()
    sl_contract = load_contract(sl_derived["contract"])
    assert sl_contract["style"]["domain_profile"] == "biomedical"
    sl_spec = load_render_spec(sl_derived["render_spec"])
    assert sl_spec["options"]["transparent"] is True
    assert float(sl_spec["options"]["font_size"]) > 16.0

    sl_plan_dir = tmp_path / "plan_slides"
    run_scifig_cli(
        [
            "render",
            sl_derived["render_spec"],
            "--contract",
            sl_derived["contract"],
            "--out-dir",
            str(sl_plan_dir),
            "--execute",
            "--cwd",
            str(tmp_path),
        ],
        cwd=tmp_path,
    ).assert_ok()

    sl_svg = sl_dir / "figure.svg"
    svg_root = assert_valid_svg(sl_svg)
    assert_qc_clean(sl_svg, allow_warnings=True)
    # Slides width_in is clamped to aspect-preserving 8.7 in x 5.8 in (626.4 x 417.6 pt)
    vb_parts = [float(x) for x in svg_root.attrib["viewBox"].split()]
    assert vb_parts[2] > 500.0 and vb_parts[3] > 350.0, (
        f"Slides SVG viewBox does not match slide-scale dimensions: {svg_root.attrib['viewBox']!r}"
    )


def test_biomedical_x_journal_x_verified_profile_x_palette_x_overrides_fignimble_plan(
    tmp_path: Path,
) -> None:
    """Unconditional Fignimble adapter plan wires all 5 style layers without mutating native source."""
    bundle = _write_fignimble_precedence_bundle(tmp_path)
    orig_source_text = bundle["source_py"].read_text(encoding="utf-8")

    plan_dir = tmp_path / "fignimble_plan"
    res = run_scifig_cli(
        [
            "render",
            str(bundle["spec_path"]),
            "--contract",
            str(bundle["contract_path"]),
            "--out-dir",
            str(plan_dir),
        ],
        cwd=tmp_path,
    ).assert_ok()

    assert res["renderer_id"] == "fignimble"
    assert res["executed"] is False
    assert bundle["source_py"].read_text(encoding="utf-8") == orig_source_text, (
        "Fignimble adapter planning must NEVER mutate native source .py"
    )

    run_cfg_path = plan_dir / "fignimble-run.json"
    assert run_cfg_path.is_file()
    cfg = json.loads(run_cfg_path.read_text(encoding="utf-8"))

    assert cfg.get("domain_profile") == "biomedical", (
        f"Expected domain_profile='biomedical' wired into fignimble-run.json: {cfg!r}"
    )
    assert cfg["journal"]["key"] == "npj-genomic-medicine"
    assert cfg["journal_profile"]["status"] == "verified"
    assert cfg["journal_profile"]["requirements"]["font_size"] == 8
    assert cfg["palette"]["semantic"]["primary"] == "#123456"
    assert cfg["style_overrides"]["rc"]["xtick.direction"] == "in"


@pytest.mark.requires_fignimble
def test_biomedical_x_journal_x_verified_profile_x_palette_x_overrides_fignimble_native(
    tmp_path: Path,
) -> None:
    """Native Fignimble execution obeys full 5-layer precedence & preserves exact 120x80 mm canvas."""
    pytest.importorskip("fignimble")

    from scifig.fignimble_runner import run as run_fignimble
    from scifig.qc import audit_pdf

    probe_path = tmp_path / "rc_probe.json"
    bundle = _write_fignimble_precedence_bundle(tmp_path, probe_json=probe_path)

    plan_dir = tmp_path / "fignimble_plan_native"
    run_scifig_cli(
        [
            "render",
            str(bundle["spec_path"]),
            "--contract",
            str(bundle["contract_path"]),
            "--out-dir",
            str(plan_dir),
        ],
        cwd=tmp_path,
    ).assert_ok()

    cfg = json.loads((plan_dir / "fignimble-run.json").read_text(encoding="utf-8"))
    info = run_fignimble(cfg)

    out_pdf = bundle["out_pdf"]
    assert_valid_pdf(out_pdf)
    assert_qc_clean(out_pdf, allow_warnings=True)

    # Exact 120 x 80 mm physical geometry preserved (never altered by biomedical profile)
    pdf_report = audit_pdf(out_pdf)
    assert float(pdf_report["width_mm"]) == pytest.approx(120.0, abs=1.5)
    assert float(pdf_report["height_mm"]) == pytest.approx(80.0, abs=1.5)

    # Verify precedence recorded at panel draw time:
    # explicit style_overrides (xtick.direction='in') > verified journal (font_size=8) > biomedical (open spines, ytick='out')
    assert probe_path.is_file(), "Panel draw(fig) did not execute rcParams probe"
    probe = json.loads(probe_path.read_text(encoding="utf-8"))
    assert probe["xtick.direction"] == "in", (
        f"Explicit style_overrides xtick.direction='in' must beat biomedical 'out': {probe!r}"
    )
    assert probe["ytick.direction"] == "out", (
        f"Non-overridden biomedical ytick.direction='out' should apply: {probe!r}"
    )
    assert probe["axes.spines.top"] is False and probe["axes.spines.right"] is False
    assert float(probe["font.size"]) == pytest.approx(8.0, abs=0.25), (
        f"Verified journal font_size=8 must beat house/biomedical defaults: {probe!r}"
    )

    scifig_meta = info.get("scifig") or {}
    assert scifig_meta.get("palette_id") == "biomed-precedence-v1"


def test_domain_profile_does_not_leak_across_subsequent_renders(tmp_path: Path) -> None:
    """Applying domain_profile='biomedical' on one render must not corrupt subsequent standard renders."""
    import matplotlib as mpl

    from scifig.qc import audit_pdf
    from scifig.style import FigureStyle, apply_publication_style
    from scifig.template_plots import render_template

    # Flush any active domain restore from earlier tests before capturing clean house baseline
    apply_publication_style()
    orig_xtick_dir = mpl.rcParams["xtick.direction"]
    orig_ytick_dir = mpl.rcParams["ytick.direction"]

    try:
        # Pre-set opposing tick directions so biomedical's 'out' -> standard restore is directly observable
        mpl.rcParams["xtick.direction"] = "in"
        mpl.rcParams["ytick.direction"] = "in"
        apply_publication_style()

        house_font_size = float(mpl.rcParams["font.size"])
        assert str(mpl.rcParams["xtick.direction"]) == "in"
        assert str(mpl.rcParams["ytick.direction"]) == "in"
        baseline_numeric = {
            key: float(mpl.rcParams[key])
            for key in (
                "errorbar.capsize",
                "xtick.major.size",
                "ytick.major.size",
                "xtick.major.pad",
                "ytick.major.pad",
            )
        }

        box_tsv = write_tsv(
            tmp_path / "box.tsv",
            ["group", "value"],
            [("Ctrl", 1.0), ("Ctrl", 2.0), ("Ctrl", 3.0), ("Tx", 5.0), ("Tx", 6.0), ("Tx", 7.0)],
        )
        roc_tsv = write_tsv(
            tmp_path / "roc.tsv",
            ["y_true", "score"],
            [(1, 0.95), (1, 0.85), (1, 0.72), (0, 0.35), (0, 0.21), (0, 0.08)],
        )

        out_biomed = tmp_path / "box_biomed.pdf"
        out_house_roc = tmp_path / "roc_house.pdf"

        render_template("distribution-box", box_tsv, out_biomed, options={"domain_profile": "biomedical"})
        assert_valid_pdf(out_biomed)

        # Confirm biomedical rcParams actually took effect during the biomedical render
        assert float(mpl.rcParams["errorbar.capsize"]) == pytest.approx(3.0)
        assert float(mpl.rcParams["xtick.major.size"]) == pytest.approx(4.5)
        assert float(mpl.rcParams["ytick.major.size"]) == pytest.approx(4.5)
        assert float(mpl.rcParams["xtick.major.pad"]) == pytest.approx(4.0)
        assert float(mpl.rcParams["ytick.major.pad"]) == pytest.approx(4.0)
        assert str(mpl.rcParams["xtick.direction"]) == "out"
        assert str(mpl.rcParams["ytick.direction"]) == "out"

        # Subsequent standard render without domain_profile
        render_template("roc", roc_tsv, out_house_roc)
        assert_valid_pdf(out_house_roc)
        assert_qc_clean(out_house_roc, allow_warnings=True)

        # Verify ROC retained exact default 5.2 x 4.6 in geometry and ALL biomedical rcParams were restored
        roc_report = audit_pdf(out_house_roc)
        assert float(roc_report["width_mm"]) == pytest.approx(5.2 * 25.4, abs=2.5)
        assert float(roc_report["height_mm"]) == pytest.approx(4.6 * 25.4, abs=2.5)
        assert float(mpl.rcParams["font.size"]) == pytest.approx(house_font_size, abs=0.1)
        for key, expected_val in baseline_numeric.items():
            assert float(mpl.rcParams[key]) == pytest.approx(expected_val, abs=1e-6), (
                f"Biomedical rcParam {key!r} leaked into subsequent standard render: "
                f"got {mpl.rcParams[key]!r}, expected {expected_val!r}"
            )
        assert str(mpl.rcParams["xtick.direction"]) == "in"
        assert str(mpl.rcParams["ytick.direction"]) == "in"

        # Explicit FigureStyle after biomedical still takes full effect
        apply_publication_style(FigureStyle(font_size=12.0))
        assert float(mpl.rcParams["font.size"]) == pytest.approx(12.0, abs=0.1)
    finally:
        mpl.rcParams["xtick.direction"] = orig_xtick_dir
        mpl.rcParams["ytick.direction"] = orig_ytick_dir
        apply_publication_style()
