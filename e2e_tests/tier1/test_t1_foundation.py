"""Tier 1 E2E Feature Coverage — Foundation & Architecture (Features #1–#9)."""

from __future__ import annotations

import importlib.util
import json
import shutil
import subprocess
import sys
import tomllib
import zipfile
from pathlib import Path

import pytest

from e2e_tests.fixtures_data import build_external_r_lmm_stats, write_json, write_tsv
from e2e_tests.helpers import (
    assert_valid_pdf,
    run_python_with_blocked_modules,
    run_scifig_cli,
    sha256_file,
    validate_stats_json_payload,
)

pytestmark = [pytest.mark.e2e, pytest.mark.tier1]


# ---------------------------------------------------------------------------
# Feature #1: Fix make_grouped_bar x-tick labels
# ---------------------------------------------------------------------------


def test_f01_make_grouped_bar_xtick_labels() -> None:
    """Feature #1: make_grouped_bar sets x-ticks to `categories` (not `labels`) and handles len mismatch."""
    import matplotlib.pyplot as plt

    from scifig import make_grouped_bar
    from scifig.plots import make_grouped_bar as plots_make_grouped_bar

    assert make_grouped_bar is plots_make_grouped_bar

    fig, ax = plt.subplots()
    categories = ["GeneA", "GeneB", "GeneC"]
    series = [[1.5, 2.5, 3.5], [2.0, 4.0, 6.0]]
    labels = ["Ctrl", "Tx"]

    containers = make_grouped_bar(ax, categories, series, labels, ylabel="Expression")
    fig.canvas.draw()

    assert len(containers) == 2
    assert [t.get_text() for t in ax.get_xticklabels()] == categories
    _, legend_labels = ax.get_legend_handles_labels()
    assert legend_labels == labels
    assert [c.get_label() for c in containers] == labels

    heights_0 = [patch.get_height() for patch in containers[0]]
    heights_1 = [patch.get_height() for patch in containers[1]]
    assert heights_0 == pytest.approx(series[0])
    assert heights_1 == pytest.approx(series[1])


# ---------------------------------------------------------------------------
# Feature #2: scifig/plots/ package refactor & template_plots facade
# ---------------------------------------------------------------------------


def test_f02_plots_package_refactor_and_facade(tmp_path: Path) -> None:
    """Feature #2: scifig.plots is a package re-exporting all 5 legacy helpers & preserving facade hooks."""
    import scifig
    import scifig.plots as plots_pkg
    import scifig.template_plots as tp

    assert hasattr(plots_pkg, "__path__"), "scifig.plots must be a package directory"

    legacy_helpers = (
        "make_grouped_bar",
        "make_trend",
        "make_heatmap",
        "make_scatter",
        "make_forest_plot",
    )
    for name in legacy_helpers:
        assert hasattr(scifig, name), f"scifig missing legacy export {name}"
        assert hasattr(plots_pkg, name), f"scifig.plots missing legacy export {name}"
        assert getattr(scifig, name) is getattr(plots_pkg, name)

    # Preserve facade attributes relied on by adapters/matplotlib_template.py
    assert isinstance(tp._RENDERERS, dict)
    for legacy_tid in ("roc", "distribution-box", "distribution-violin", "kaplan-meier", "forest-simple"):
        assert legacy_tid in tp._RENDERERS
    assert callable(tp.apply_publication_style)
    assert callable(tp._save)

    # Verify monkey-patch hook interception on template_plots
    roc_tsv = write_tsv(
        tmp_path / "roc.tsv",
        ["y_true", "score"],
        [(1, 0.92), (1, 0.81), (1, 0.74), (0, 0.35), (0, 0.22), (0, 0.11)],
    )
    out_pdf = tmp_path / "roc.pdf"
    hook_calls = {"style": 0, "save": 0}
    orig_style = tp.apply_publication_style
    orig_save = tp._save

    def _wrapped_style(*args, **kwargs):
        hook_calls["style"] += 1
        return orig_style(*args, **kwargs)

    def _wrapped_save(*args, **kwargs):
        hook_calls["save"] += 1
        return orig_save(*args, **kwargs)

    tp.apply_publication_style = _wrapped_style
    tp._save = _wrapped_save
    try:
        written = tp.render_template("roc", roc_tsv, out_pdf)
    finally:
        tp.apply_publication_style = orig_style
        tp._save = orig_save

    assert hook_calls["style"] >= 1, "render_template must invoke module-level apply_publication_style hook"
    assert hook_calls["save"] >= 1, "render_template must invoke module-level _save hook"
    assert written
    assert_valid_pdf(out_pdf)


# ---------------------------------------------------------------------------
# Feature #3: Optional extras & lazy imports
# ---------------------------------------------------------------------------


def test_f03_optional_extras_and_lazy_imports(repo_root: Path, tmp_path: Path) -> None:
    """Feature #3: pyproject.toml defines stats/survival extras & domain/*.yaml; core imports lazily."""
    pyproject = tomllib.loads((repo_root / "pyproject.toml").read_text(encoding="utf-8"))
    project = pyproject["project"]
    opt_deps = project["optional-dependencies"]

    assert "stats" in opt_deps, "pyproject.toml missing optional extra 'stats'"
    stats_joined = " ".join(opt_deps["stats"]).lower()
    assert "scipy" in stats_joined
    assert "statsmodels" in stats_joined

    assert "survival" in opt_deps, "pyproject.toml missing optional extra 'survival'"
    assert "lifelines" in " ".join(opt_deps["survival"]).lower()

    # Core dependencies must NOT force scipy/statsmodels/lifelines
    core_deps_joined = " ".join(project.get("dependencies", [])).lower()
    for optional_pkg in ("scipy", "statsmodels", "lifelines"):
        assert optional_pkg not in core_deps_joined

    pkg_data = pyproject["tool"]["setuptools"]["package-data"]["scifig.resources"]
    assert "domain/*.yaml" in pkg_data, f"Missing 'domain/*.yaml' in package-data: {pkg_data!r}"

    # Verify core import works cleanly with scipy, statsmodels, and lifelines blocked
    proc = run_python_with_blocked_modules(
        "import sys, scifig\n"
        "for mod in ('scipy', 'statsmodels', 'lifelines'):\n"
        "    assert mod not in sys.modules, f'{mod} eagerly imported!'\n"
        "print('OK')\n",
        blocked=("scipy", "statsmodels", "lifelines"),
        cwd=tmp_path,
    )
    assert proc.returncode == 0, f"Core import failed when optional deps blocked:\n{proc.stderr}"
    assert "OK" in proc.stdout


# ---------------------------------------------------------------------------
# Feature #4: stats-result.schema.json + loader/validator
# ---------------------------------------------------------------------------


def test_f04_stats_result_schema_and_loader(repo_root: Path, tmp_path: Path) -> None:
    """Feature #4: Draft 2020-12 stats-result.schema.json validates round-trip, external import & deterministic hash."""
    import scifig.stats.schema as stats_schema
    from scifig.resource_loader import resource_json

    schema = resource_json("stats-result.schema.json")
    assert schema["$id"] == "https://example.local/scientific-figures/stats-result.schema.json"
    assert schema["properties"]["schema_version"]["const"] == 1

    # Valid external R LMM stats fixture
    r_lmm = build_external_r_lmm_stats(tmp_path)
    validate_stats_json_payload(r_lmm["payload"], repo_root=repo_root)

    # Round-trip & deterministic SHA-256 via scifig.stats.schema
    out1 = tmp_path / "rt1.json"
    out2 = tmp_path / "rt2.json"
    stats_schema.validate_stats_result(r_lmm["payload"])
    stats_schema.write_stats_result(r_lmm["payload"], out1)
    stats_schema.write_stats_result(r_lmm["payload"], out2)
    loaded = stats_schema.load_stats_result(out1)
    assert loaded["analysis_id"] == r_lmm["payload"]["analysis_id"]
    assert sha256_file(out1) == sha256_file(out2)

    h1 = stats_schema.canonical_stats_sha256(r_lmm["payload"])
    h2 = stats_schema.canonical_stats_sha256(loaded)
    assert len(h1) == 64 and h1 == h2 and all(c in "0123456789abcdef" for c in h1)

    # External stats import (from file path and from dict without mutating caller)
    imported_from_file = stats_schema.import_external_stats(
        r_lmm["path"],
        external_script="scripts/fit_lme4.R",
        notes="Imported external R lme4 mixed model result",
    )
    validate_stats_json_payload(imported_from_file, repo_root=repo_root)
    assert imported_from_file["analysis_id"] == r_lmm["payload"]["analysis_id"]
    assert imported_from_file["provenance"]["external_script"] == "scripts/fit_lme4.R"
    assert imported_from_file["provenance"]["notes"] == "Imported external R lme4 mixed model result"

    raw_copy = json.loads(json.dumps(r_lmm["payload"]))
    raw_copy.pop("provenance", None)
    raw_snapshot = json.dumps(raw_copy, sort_keys=True)
    imported_from_dict = stats_schema.import_external_stats(raw_copy)
    validate_stats_json_payload(imported_from_dict, repo_root=repo_root)
    assert json.dumps(raw_copy, sort_keys=True) == raw_snapshot, (
        "import_external_stats must not mutate caller payload dictionary"
    )
    assert imported_from_dict["provenance"]["timestamp_utc"]

    # Invalid payload (missing analysis_id) must fail validation, load, and external import
    bad_payload = dict(r_lmm["payload"])
    bad_payload.pop("analysis_id", None)
    bad_path = write_json(tmp_path / "bad_stats.json", bad_payload)
    with pytest.raises(stats_schema.StatsValidationError):
        stats_schema.validate_stats_result(bad_payload)
    with pytest.raises(stats_schema.StatsValidationError):
        stats_schema.load_stats_result(bad_path)
    with pytest.raises(stats_schema.StatsValidationError):
        stats_schema.import_external_stats(bad_path)


# ---------------------------------------------------------------------------
# Feature #5: figure-contract.schema.json statistics extension
# ---------------------------------------------------------------------------


def test_f05_figure_contract_statistics_extension(tmp_path: Path) -> None:
    """Feature #5: Empty statistics:{} stays valid; structured statistics fields validate & reject bad values."""
    from scifig.contract import ContractValidationError, new_contract, save_contract, validate_contract

    # (a) Legacy empty statistics: {}
    c_empty = new_contract(
        "fig_empty_stats",
        purpose="manuscript",
        claim="Legacy contract with empty statistics object remains valid.",
    )
    assert c_empty["statistics"] == {}
    validate_contract(c_empty)

    # (b) Enriched contract with full structured statistics metadata
    c_full = new_contract(
        "fig_rich_stats",
        purpose="manuscript",
        claim="Treatment reduces biomarker concentration relative to control.",
    )
    c_full["statistics"] = {
        "stats_file": "stats.json",
        "stats_sha256": "a" * 64,
        "experimental_unit": "mouse",
        "paired": False,
        "replicate_structure": "independent",
        "error_bar_type": "CI95",
        "tests_declared": ["welch_t"],
        "multiple_testing_correction": "holm",
        "annotation_style": "explicit_p",
        "domain_context": "clinical",
        "normality_gate_used": False,
        "evaluable_denominator_note": "All 24 randomized subjects evaluable.",
        "missing_data_handling": "Complete-case analysis; 0 missing.",
        "alpha": 0.05,
    }
    validate_contract(c_full)
    full_path = save_contract(c_full, tmp_path / "rich_contract.yaml")
    cli_ok = run_scifig_cli(["validate", str(full_path)], cwd=tmp_path).assert_ok()
    assert cli_ok["valid"] is True

    # (c) Invalid stats_sha256 & invalid error_bar_type must fail validation
    c_bad_hash = new_contract("fig_bad_hash", purpose="manuscript", claim="Bad hash test.")
    c_bad_hash["statistics"] = {"stats_sha256": "not-a-valid-sha256"}
    with pytest.raises(ContractValidationError):
        validate_contract(c_bad_hash)

    c_bad_err = new_contract("fig_bad_err", purpose="manuscript", claim="Bad error bar test.")
    c_bad_err["statistics"] = {"error_bar_type": "MYSTERY_BAR"}
    with pytest.raises(ContractValidationError):
        validate_contract(c_bad_err)


# ---------------------------------------------------------------------------
# Feature #6: manifest.py stats provenance & env capture
# ---------------------------------------------------------------------------


def test_f06_manifest_stats_provenance_and_env(tmp_path: Path) -> None:
    """Feature #6: manifest hashes stats.json in files.inputs, captures scipy/statsmodels/lifelines, detects drift."""
    from scifig.contract import new_contract, save_contract
    from scifig.manifest import capture_environment

    env = capture_environment()
    pkgs = env["packages"]
    for pkg_name in ("scipy", "statsmodels", "lifelines"):
        assert pkg_name in pkgs, f"capture_environment() missing key {pkg_name!r}"

    r_lmm = build_external_r_lmm_stats(tmp_path)
    stats_path = r_lmm["path"]
    stats_hash = sha256_file(stats_path)

    data_file = write_tsv(tmp_path / "data.tsv", ["group", "value"], [("A", 1.0), ("B", 2.0)])
    out_pdf = tmp_path / "fig.pdf"
    out_pdf.write_bytes(b"%PDF-1.4\n%stub\n%%EOF\n")

    contract = new_contract("fig_manifest_stats", purpose="manuscript", claim="Stats manifest test.")
    contract["statistics"] = {
        "stats_file": stats_path.name,
        "stats_sha256": stats_hash,
    }
    contract_path = save_contract(contract, tmp_path / "contract.yaml")
    manifest_path = tmp_path / "manifest.json"

    res = run_scifig_cli(
        [
            "manifest",
            str(contract_path),
            "--renderer",
            "matplotlib",
            "--input",
            str(data_file),
            "--stats",
            str(stats_path),
            "--output",
            str(out_pdf),
            "--project-root",
            str(tmp_path),
            "--write",
            str(manifest_path),
        ],
        cwd=tmp_path,
    )
    res.assert_ok()

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    # files.inputs must include stats.json hash (preserving files additionalProperties: false)
    assert set(manifest["files"].keys()) == {"inputs", "code", "outputs"}
    input_hashes = {entry["sha256"] for entry in manifest["files"]["inputs"]}
    assert stats_hash in input_hashes, "stats.json SHA-256 missing from manifest.files.inputs"

    # Repro check passes before tamper
    repro_ok = run_scifig_cli(
        ["repro-check", str(manifest_path), "--project-root", str(tmp_path)],
        cwd=tmp_path,
    ).assert_ok()
    assert repro_ok["ok"] is True

    # Tamper 1 byte in stats.json -> repro-check MUST fail with exit code 2
    stats_path.write_text(stats_path.read_text(encoding="utf-8") + " ", encoding="utf-8")
    repro_fail = run_scifig_cli(
        ["repro-check", str(manifest_path), "--project-root", str(tmp_path)],
        cwd=tmp_path,
    )
    assert repro_fail.returncode == 2
    fail_payload = repro_fail.json_stdout()
    assert fail_payload["ok"] is False
    assert fail_payload["reasons"]


# ---------------------------------------------------------------------------
# Feature #7: text_artifacts.py verified stats support
# ---------------------------------------------------------------------------


def test_f07_text_artifacts_verified_stats_support(tmp_path: Path) -> None:
    """Feature #7: Exact backward-compatible fallback on empty stats; surfaces verified metadata when present."""
    from scifig.contract import new_contract, save_contract
    from scifig.text_artifacts import build_text_artifacts

    # (a) Empty statistics: {} -> exact backward-compatible fallback
    c_empty = new_contract("fig_text_empty", purpose="manuscript", claim="Baseline comparison.")
    p_empty = save_contract(c_empty, tmp_path / "empty.yaml")
    art_empty = build_text_artifacts(p_empty)
    assert art_empty["needs_scientific_completion"] is True
    assert "must be added from the verified analysis" in art_empty["caption_draft"]
    assert "p =" not in art_empty["caption_draft"]
    assert "Visual appearance is not used to infer values" in art_empty["alt_text_draft"]

    # (b) Verified statistics metadata present
    c_rich = new_contract("fig_text_rich", purpose="manuscript", claim="Drug reduces tumor volume.")
    c_rich["statistics"] = {
        "experimental_unit": "mouse",
        "error_bar_type": "CI95",
        "tests_declared": ["welch_t"],
        "multiple_testing_correction": "holm",
        "annotation_style": "explicit_p",
    }
    p_rich = save_contract(c_rich, tmp_path / "rich.yaml")
    art_rich = run_scifig_cli(["text", str(p_rich)], cwd=tmp_path).assert_ok()
    assert art_rich["needs_scientific_completion"] is True
    caption_lower = art_rich["caption_draft"].lower()
    assert any(tok in caption_lower for tok in ("ci95", "95%", "welch", "holm", "mouse")), (
        f"Verified statistical metadata not reflected in caption_draft: {art_rich['caption_draft']!r}"
    )
    # Must never fabricate unlisted numeric p-values
    assert "p = 0.0" not in caption_lower


# ---------------------------------------------------------------------------
# Feature #8: style.domain_profile: "biomedical"
# ---------------------------------------------------------------------------


def test_f08_biomedical_domain_profile_wiring(tmp_path: Path) -> None:
    """Feature #8: styles/domain/biomedical.yaml loads cleanly and applies non-destructively."""
    import matplotlib as mpl

    from scifig.resource_loader import load_domain_profile
    from scifig.style import FigureStyle, apply_publication_style
    from scifig.template_plots import render_template

    profile = load_domain_profile("biomedical")
    assert isinstance(profile, dict)
    assert any(
        "biomedical" in str(profile.get(k, "")).lower()
        for k in ("profile_id", "domain_profile", "domain", "name")
    ), f"Biomedical domain profile missing expected identifier key: {profile!r}"
    # Must NOT lock canvas dimensions
    assert "width_in" not in profile and "height_in" not in profile

    # Pre-set ticks to "in" so we prove domain_profile="biomedical" actively resets them to "out"
    mpl.rcParams["xtick.direction"] = "in"
    mpl.rcParams["ytick.direction"] = "in"

    # Direct call (NEVER via call_with_supported_kwargs) to enforce domain_profile signature & behavior
    custom = FigureStyle(font_size=9.5)
    apply_publication_style(custom, domain_profile="biomedical")
    assert mpl.rcParams["font.size"] == pytest.approx(9.5)
    assert mpl.rcParams["axes.spines.top"] is False
    assert mpl.rcParams["axes.spines.right"] is False
    assert mpl.rcParams["xtick.direction"] == "out"
    assert mpl.rcParams["ytick.direction"] == "out"

    # render_template must cleanly consume options={"domain_profile": "biomedical"} without TypeError
    box_tsv = write_tsv(
        tmp_path / "box.tsv",
        ["group", "value"],
        [("Ctrl", 1.0), ("Ctrl", 2.0), ("Ctrl", 3.0), ("Tx", 5.0), ("Tx", 6.0), ("Tx", 7.0)],
    )
    out_pdf = tmp_path / "box_biomed.pdf"
    render_template("distribution-box", box_tsv, out_pdf, options={"domain_profile": "biomedical"})
    assert_valid_pdf(out_pdf)


# ---------------------------------------------------------------------------
# Feature #9: Resource mirror sync & wheel packaging
# ---------------------------------------------------------------------------


def test_f09_resource_mirror_sync_and_wheel_packaging(repo_root: Path, tmp_path: Path) -> None:
    """Feature #9: Repo canonical files match packaged mirrors exactly and wheel includes new resources."""
    import yaml

    from scifig.resource_loader import resource_json, resource_yaml

    json_pairs = [
        (repo_root / "assets" / "render_registry.json", "render_registry.json"),
        (repo_root / "templates" / "catalog.json", "template_catalog.json"),
        (repo_root / "schemas" / "figure-contract.schema.json", "figure-contract.schema.json"),
        (repo_root / "schemas" / "figure-manifest.schema.json", "figure-manifest.schema.json"),
        (repo_root / "schemas" / "stats-result.schema.json", "stats-result.schema.json"),
    ]
    for disk_path, res_name in json_pairs:
        assert disk_path.exists(), f"Missing canonical file {disk_path}"
        assert json.loads(disk_path.read_text(encoding="utf-8")) == resource_json(res_name), (
            f"Mirror drift between {disk_path} and packaged resource {res_name}"
        )

    biomed_disk = repo_root / "styles" / "domain" / "biomedical.yaml"
    assert biomed_disk.exists(), f"Missing canonical {biomed_disk}"
    assert yaml.safe_load(biomed_disk.read_text(encoding="utf-8")) == resource_yaml("domain/biomedical.yaml")

    # Stage a clean copy of packaging inputs inside tmp_path so zero build/egg-info
    # artifacts are ever created inside repo_root.
    pkg_src = tmp_path / "pkg_src"
    pkg_src.mkdir()
    shutil.copy2(repo_root / "pyproject.toml", pkg_src / "pyproject.toml")
    readme_path = repo_root / "README.md"
    if readme_path.is_file():
        shutil.copy2(readme_path, pkg_src / "README.md")
    for license_path in repo_root.glob("LICENSE*"):
        if license_path.is_file():
            shutil.copy2(license_path, pkg_src / license_path.name)
    shutil.copytree(
        repo_root / "src",
        pkg_src / "src",
        ignore=shutil.ignore_patterns("*.egg-info", "__pycache__", "*.pyc"),
    )

    dist_dir = tmp_path / "dist"
    dist_dir.mkdir()
    build_cmd = [sys.executable, "-m", "build", "--wheel", "--outdir", str(dist_dir)]
    if importlib.util.find_spec("setuptools") is not None:
        build_cmd.append("--no-isolation")
    build_cmd.append(str(pkg_src))

    proc = subprocess.run(
        build_cmd,
        cwd=str(tmp_path),
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert proc.returncode == 0, f"Wheel build failed:\nstdout={proc.stdout}\nstderr={proc.stderr}"
    wheels = list(dist_dir.glob("*.whl"))
    assert len(wheels) == 1, f"Expected 1 wheel in {dist_dir}, found {wheels}"

    with zipfile.ZipFile(wheels[0]) as zf:
        names = set(zf.namelist())
    assert "scifig/resources/stats-result.schema.json" in names
    assert "scifig/resources/domain/biomedical.yaml" in names
