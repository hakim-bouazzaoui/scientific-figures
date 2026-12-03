from __future__ import annotations

import json
import sys
import types
from pathlib import Path

import matplotlib as mpl
import pytest

from scifig import fignimble_runner
from scifig.adapters import execute_adapter_plan, plan_adapter
from scifig.cli import main as cli_main
from scifig.contract import new_contract, save_contract
from scifig.derivatives import derive_powerpoint_bundle
from scifig.fignimble_runner import (
    DOMAIN_FORBIDDEN_RC_KEYS,
    TYPOGRAPHY_RC_KEYS,
    _merge_style_rc,
)
from scifig.render_spec import save_render_spec
from scifig.resource_loader import load_domain_profile
from scifig.style import (
    _ACTIVE_DOMAIN_RESTORE,
    _DOMAIN_FORBIDDEN_RC_KEYS,
    FigureStyle,
    apply_publication_style,
    resolve_domain_rc,
)
from scifig.template_plots import render_template


def test_load_domain_profile_biomedical_and_alias() -> None:
    bio = load_domain_profile("biomedical")
    alias = load_domain_profile("domain-biomedical-v1")
    assert bio == alias
    assert bio["profile_id"] == "domain-biomedical-v1"
    assert bio["domain"] == "biomedical"


def test_biomedical_yaml_clean_room_non_locking_invariants() -> None:
    bio = load_domain_profile("biomedical")
    assert bio["provenance"]["upstream_code_vendored"] is False
    assert bio["axes"]["top_spine"] is False
    assert bio["axes"]["right_spine"] is False
    assert bio["axes"]["tick_direction"] == "out"
    assert bio["errorbar"]["require_explicit_metric_label"] is True

    ann = bio["statistics_annotations"]
    assert ann["default_style"] == "explicit_p"
    assert ann["mandatory_explicit_p_contexts"] == ["survival", "oncology"]
    assert ann["stars_allowed_contexts"] == ["experimental"]

    assert "palette" not in bio
    assert "canvas" not in bio
    assert "typography" not in bio
    rc_defaults = bio["rc_defaults"]
    assert set(rc_defaults).isdisjoint(_DOMAIN_FORBIDDEN_RC_KEYS)
    assert set(rc_defaults).isdisjoint(TYPOGRAPHY_RC_KEYS)


def test_load_domain_profile_rejects_unknown_and_unsafe_names() -> None:
    with pytest.raises(KeyError, match="No packaged domain profile"):
        load_domain_profile("unknown")
    for bad in ("", "   ", "../house-figures4papers", "domain/biomedical", "a\\b", "bio\x00x"):
        with pytest.raises(ValueError):
            load_domain_profile(bad)
    with pytest.raises(ValueError):
        load_domain_profile(123)  # type: ignore[arg-type]


def test_resolve_domain_rc_strips_forbidden_typography_geometry_palette_keys() -> None:
    assert DOMAIN_FORBIDDEN_RC_KEYS == _DOMAIN_FORBIDDEN_RC_KEYS
    synthetic = {
        "rc_defaults": {
            "xtick.direction": "out",
            "errorbar.capsize": 3.0,
            "font.size": 99,
            "font.family": "serif",
            "font.weight": "bold",
            "legend.title_fontsize": 20,
            "figure.labelsize": 20,
            "text.usetex": True,
            "pdf.fonttype": 3,
            "ps.fonttype": 3,
            "svg.fonttype": "path",
            "figure.figsize": [20, 10],
            "savefig.bbox": "tight",
            "image.cmap": "jet",
            "axes.prop_cycle": "forbidden",
            "axes.linewidth": 9.9,
            "savefig.transparent": True,
        }
    }
    resolved = resolve_domain_rc(synthetic)
    assert resolved == {"xtick.direction": "out", "errorbar.capsize": 3.0}


def test_apply_publication_style_precedence_and_no_cross_call_leak() -> None:
    apply_publication_style()
    baseline_capsize = mpl.rcParams["errorbar.capsize"]

    apply_publication_style(domain_profile="biomedical")
    assert mpl.rcParams["xtick.direction"] == "out"
    assert mpl.rcParams["ytick.direction"] == "out"
    assert mpl.rcParams["errorbar.capsize"] == 3.0
    assert mpl.rcParams["xtick.major.size"] == 4.5
    assert mpl.rcParams["font.size"] == 16
    assert mpl.rcParams["axes.linewidth"] == 2.5

    apply_publication_style(
        FigureStyle(font_size=24, axes_linewidth=1.4, show_top_spine=True),
        domain_profile="biomedical",
    )
    assert mpl.rcParams["font.size"] == 24
    assert mpl.rcParams["axes.linewidth"] == 1.4
    assert mpl.rcParams["axes.spines.top"] is True
    assert mpl.rcParams["errorbar.capsize"] == 3.0

    # Failed invalid domain_profile call MUST leave rcParams and restore map untouched
    apply_publication_style(domain_profile="biomedical")
    restore_snapshot = dict(_ACTIVE_DOMAIN_RESTORE)
    grid_before = mpl.rcParams["axes.grid"]
    capsize_before = mpl.rcParams["errorbar.capsize"]
    xtick_dir_before = mpl.rcParams["xtick.direction"]
    with pytest.raises(KeyError, match="No packaged domain profile"):
        apply_publication_style(domain_profile="nonexistent")
    assert mpl.rcParams["errorbar.capsize"] == capsize_before
    assert dict(_ACTIVE_DOMAIN_RESTORE) == restore_snapshot

    # Invalid rcParam value inside dict domain_profile MUST be atomic
    with pytest.raises(ValueError):
        apply_publication_style(
            domain_profile={"rc_defaults": {"axes.grid": True, "xtick.direction": "BOGUS"}}
        )
    assert mpl.rcParams["axes.grid"] == grid_before
    assert mpl.rcParams["errorbar.capsize"] == capsize_before
    assert mpl.rcParams["xtick.direction"] == xtick_dir_before
    assert dict(_ACTIVE_DOMAIN_RESTORE) == restore_snapshot

    # Unknown rcParam key inside dict domain_profile MUST be atomic
    with pytest.raises(KeyError, match="not.a.real.rcparam"):
        apply_publication_style(
            domain_profile={"rc_defaults": {"axes.grid": True, "not.a.real.rcparam": 1}}
        )
    assert mpl.rcParams["axes.grid"] == grid_before
    assert mpl.rcParams["errorbar.capsize"] == capsize_before
    assert mpl.rcParams["xtick.direction"] == xtick_dir_before
    assert dict(_ACTIVE_DOMAIN_RESTORE) == restore_snapshot

    # Invalid domain_profile value even when overridden by FigureStyle MUST be atomic
    with pytest.raises(ValueError):
        apply_publication_style(
            FigureStyle(show_top_spine=True),
            domain_profile={"rc_defaults": {"axes.spines.top": "BOGUS"}},
        )
    assert mpl.rcParams["axes.spines.top"] is False
    assert mpl.rcParams["errorbar.capsize"] == capsize_before
    assert dict(_ACTIVE_DOMAIN_RESTORE) == restore_snapshot

    # Plain call restores domain-only keys without leaking biomedical defaults
    apply_publication_style()
    assert mpl.rcParams["errorbar.capsize"] == baseline_capsize
    assert mpl.rcParams["font.size"] == 16
    assert mpl.rcParams["axes.linewidth"] == 2.5


def test_cli_render_propagates_contract_domain_profile_and_respects_opt_out(
    tmp_path: Path,
) -> None:
    data = tmp_path / "roc.tsv"
    data.write_text("y_true\tscore\n0\t0.1\n0\t0.2\n1\t0.8\n1\t0.9\n", encoding="utf-8")

    contract = new_contract("fig_dom", purpose="manuscript", claim="Domain propagation test.")
    contract["style"]["domain_profile"] = "biomedical"
    contract_path = save_contract(contract, tmp_path / "contract.yaml")

    spec_inherit = {
        "schema_version": 1,
        "figure_type": "roc_pr_calibration",
        "renderer_id": "matplotlib",
        "inputs": {"data": str(data)},
        "output": {"path": str(tmp_path / "inherit.pdf"), "dpi": 150},
        "options": {"template_id": "roc"},
    }
    spec_inherit_path = save_render_spec(spec_inherit, tmp_path / "spec_inherit.yaml")
    plan_dir1 = tmp_path / "plan1"
    rc1 = cli_main(
        [
            "render",
            str(spec_inherit_path),
            "--contract",
            str(contract_path),
            "--out-dir",
            str(plan_dir1),
        ]
    )
    assert rc1 == 0
    script1 = (plan_dir1 / "render_matplotlib_template.py").read_text(encoding="utf-8")
    assert "_domain_profile = 'biomedical'" in script1

    spec_optout = {
        "schema_version": 1,
        "figure_type": "roc_pr_calibration",
        "renderer_id": "matplotlib",
        "inputs": {"data": str(data)},
        "output": {"path": str(tmp_path / "optout.pdf"), "dpi": 150},
        "options": {"template_id": "roc", "domain_profile": None},
    }
    spec_optout_path = save_render_spec(spec_optout, tmp_path / "spec_optout.yaml")
    plan_dir2 = tmp_path / "plan2"
    rc2 = cli_main(
        [
            "render",
            str(spec_optout_path),
            "--contract",
            str(contract_path),
            "--out-dir",
            str(plan_dir2),
        ]
    )
    assert rc2 == 0
    script2 = (plan_dir2 / "render_matplotlib_template.py").read_text(encoding="utf-8")
    assert "_domain_profile = None" in script2


def test_matplotlib_medium_derivative_and_direct_render_with_biomedical(
    tmp_path: Path,
) -> None:
    data = tmp_path / "roc.tsv"
    data.write_text("y_true\tscore\n0\t0.1\n0\t0.3\n1\t0.7\n1\t0.9\n", encoding="utf-8")

    # Direct Python render_template accepts domain_profile, stats, palette_path cleanly
    direct_out = tmp_path / "direct.pdf"
    render_template(
        "roc",
        data,
        direct_out,
        options={
            "domain_profile": "biomedical",
            "stats": {"schema_version": 1},
            "palette_path": "/nonexistent/palette.yaml",
        },
    )
    assert direct_out.is_file()

    # PowerPoint bundle preserves domain_profile alongside slide font_size & transparency
    contract = new_contract("fig_ppt", purpose="manuscript", claim="Slide derivative test.")
    contract["style"]["domain_profile"] = "biomedical"
    contract_path = save_contract(contract, tmp_path / "contract.yaml")
    spec = {
        "schema_version": 1,
        "figure_type": "roc_pr_calibration",
        "renderer_id": "matplotlib",
        "inputs": {"data": str(data)},
        "output": {"path": str(tmp_path / "manuscript.pdf"), "width_in": 6.0, "height_in": 4.0, "dpi": 300},
        "options": {"template_id": "roc"},
    }
    spec_path = save_render_spec(spec, tmp_path / "render.yaml")
    bundle = derive_powerpoint_bundle(contract_path, spec_path, tmp_path / "slides")
    png_spec_text = Path(bundle["png_render_spec"]).read_text(encoding="utf-8")
    assert "domain_profile: biomedical" in png_spec_text

    from scifig.render_spec import load_render_spec

    png_spec = load_render_spec(bundle["png_render_spec"])
    assert png_spec["options"]["domain_profile"] == "biomedical"
    assert png_spec["options"]["transparent"] is True
    assert float(png_spec["options"]["font_size"]) >= 18.0
    plan = plan_adapter(png_spec, tmp_path / "slides_plan")
    exec_res = execute_adapter_plan(plan)
    assert exec_res["returncode"] == 0
    assert Path(png_spec["output"]["path"]).is_file()


def test_adapters_fail_fast_on_unknown_domain_profile(tmp_path: Path) -> None:
    data = tmp_path / "d.tsv"
    data.write_text("y_true\tscore\n0\t0.1\n1\t0.9\n", encoding="utf-8")
    mpl_spec = {
        "schema_version": 1,
        "figure_type": "roc_pr_calibration",
        "renderer_id": "matplotlib",
        "inputs": {"data": str(data)},
        "output": {"path": str(tmp_path / "out.pdf")},
        "options": {"template_id": "roc", "domain_profile": "nonexistent"},
    }
    with pytest.raises(KeyError, match="No packaged domain profile"):
        plan_adapter(mpl_spec, tmp_path / "mpl_plan")

    fig_py = tmp_path / "fig.py"
    fig_py.write_text("# dummy figure\n", encoding="utf-8")
    fn_spec = {
        "schema_version": 1,
        "figure_type": "multipanel_composite",
        "renderer_id": "fignimble",
        "inputs": {"figure": str(fig_py)},
        "output": {"path": str(tmp_path / "out.pdf")},
        "options": {"domain_profile": "nonexistent"},
    }
    with pytest.raises(KeyError, match="No packaged domain profile"):
        plan_adapter(fn_spec, tmp_path / "fn_plan")

    # Dict / empty domain_profile rejected with ValueError in both adapters
    for bad_profile in ({"rc_defaults": {"xtick.direction": "out"}}, "", "   ", 42):
        fn_bad = {
            **fn_spec,
            "options": {"domain_profile": bad_profile},
        }
        with pytest.raises(ValueError, match="non-empty string"):
            plan_adapter(fn_bad, tmp_path / "fn_plan_bad")


def test_fignimble_adapter_and_merge_style_rc_precedence(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fig_py = tmp_path / "composite.py"
    fig_py.write_text("# native fignimble source\n", encoding="utf-8")
    fn_spec = {
        "schema_version": 1,
        "figure_type": "multipanel_composite",
        "renderer_id": "fignimble",
        "inputs": {"figure": str(fig_py)},
        "output": {"path": str(tmp_path / "composite.pdf")},
        "options": {"domain_profile": " biomedical "},
    }
    plan = plan_adapter(fn_spec, tmp_path / "fn_plan")
    assert plan["analysis"]["domain_profile"] == "biomedical"
    run_cfg = json.loads((tmp_path / "fn_plan" / "fignimble-run.json").read_text(encoding="utf-8"))
    assert run_cfg["domain_profile"] == "biomedical"

    # Pure unit test of _merge_style_rc precedence (runs without fignimble installed)
    domain_rc = resolve_domain_rc("biomedical")
    base_rc = {
        "font.size": 14,
        "font.serif": ["Times"],
        "font.monospace": ["Courier"],
        "legend.title_fontsize": 12,
        "axes.linewidth": 2.0,
        "xtick.major.width": 1.8,
        "xtick.major.size": 6.0,  # overrides domain_rc's 4.5
    }
    merged = _merge_style_rc(
        base_rc,
        domain_rc=domain_rc,
        strip_typography=True,
        transparent=True,
        explicit_rc={"errorbar.capsize": 5.0, "axes.facecolor": "#111111"},
    )
    assert merged["xtick.direction"] == "out"
    assert merged["xtick.major.size"] == 6.0  # base_rc beat domain_rc
    assert "font.size" not in merged  # stripped for journal typography
    assert "font.serif" not in merged
    assert "font.monospace" not in merged
    assert "legend.title_fontsize" not in merged
    assert "axes.linewidth" not in merged
    assert "xtick.major.width" not in merged
    assert merged["savefig.transparent"] is True
    assert merged["figure.facecolor"] == "none"
    assert merged["axes.facecolor"] == "#111111"  # explicit_rc beat transparent
    assert merged["errorbar.capsize"] == 5.0  # explicit_rc beat domain_rc

    # _merge_style_rc MUST strip forbidden domain keys even when strip_typography=False
    adversarial_domain_rc = {
        "xtick.direction": "out",
        "font.size": 42,
        "font.serif": ["Comic Sans"],
        "figure.figsize": [20, 10],
        "axes.prop_cycle": "forbidden",
        "figure.facecolor": "black",
        "image.cmap": "jet",
        "axes.linewidth": 9.0,
    }
    merged_nostrip = _merge_style_rc({}, domain_rc=adversarial_domain_rc, strip_typography=False)
    assert merged_nostrip == {"xtick.direction": "out"}

    # fignimble_runner.run() fails fast on empty string domain_profile="" instead of coercing to None
    fake_fn = types.ModuleType("fignimble")
    fake_fn.Labels = object
    fake_fn.Style = object
    fake_fn_render = types.ModuleType("fignimble.render")
    fake_fn_render.Renderer = object
    monkeypatch.setitem(sys.modules, "fignimble", fake_fn)
    monkeypatch.setitem(sys.modules, "fignimble.render", fake_fn_render)
    monkeypatch.setattr("scifig.fignimble_journals.register_extensions", lambda: None)
    with pytest.raises(ValueError, match="non-empty string"):
        fignimble_runner.run(
            {
                "source": str(fig_py),
                "output": str(tmp_path / "empty_domain.pdf"),
                "domain_profile": "",
            }
        )
