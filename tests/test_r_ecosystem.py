"""TDD tests for scifig.r (offline mocked unit tests + guarded live R integration tests)."""

from __future__ import annotations

import hashlib
import json
import subprocess
import xml.etree.ElementTree as ET
from pathlib import Path
from types import SimpleNamespace

import pytest

from scifig.r import (
    RRunResult,
    RRuntimeInfo,
    RScriptExecutionError,
    capture_r_environment,
    detect_r_runtime,
    dispatch_r,
    generate_install_plan,
    get_package,
    list_packages,
    list_tiers,
    materialize_r_theme,
    register_r_subparser,
    run_r_script,
    write_r_context,
)
from scifig.r.cli import main as r_cli_main
from scifig.resource_loader import resource_text
from scifig.tokens import resolve_style_tokens


# ---------------------------------------------------------------------------
# 1. Offline package catalog & read-only install plan tests (zero R required)
# ---------------------------------------------------------------------------


def test_r_package_catalog_tiers_filters_and_lookup() -> None:
    tiers = list_tiers()
    tier_ids = [t["tier"] for t in tiers]
    expected_tiers = [
        "core",
        "layout_and_scales",
        "stats_uncertainty",
        "clinical_oncology",
        "genomics_omics",
        "phylogenetics_bio",
        "math_physics_networks",
        "ml_dl_interpretability",
        "publication_tables",
    ]
    assert tier_ids == expected_tiers
    assert all(t["package_count"] > 0 for t in tiers)

    all_pkgs = list_packages()
    assert len(all_pkgs) >= 75

    # Filter by tier
    clin = list_packages(tier="clinical_oncology")
    clin_names = {p["name"] for p in clin}
    assert {"consort", "ggalluvial", "ggsurvfit", "forestploter", "dcurves"}.issubset(clin_names)
    assert all(p["tier"] == "clinical_oncology" for p in clin)

    # Filter by domain
    oncology = list_packages(domain="oncology")
    assert any(p["name"] == "maftools" for p in oncology)
    assert all("oncology" in [d.lower() for d in p["domains"]] for p in oncology)

    # Filter by figure_type
    raincloud = list_packages(figure_type="raincloud")
    assert [p["name"] for p in raincloud] == ["ggdist"]

    # Filter by repo
    bioc = list_packages(repo="Bioconductor")
    assert len(bioc) >= 10
    assert all(p["repo"] == "Bioconductor" for p in bioc)
    assert any(p["name"] == "ComplexHeatmap" for p in bioc)

    # Filter by license_contains
    mit_core = list_packages(tier="core", license_contains="MIT")
    assert any(p["name"] == "ggplot2" for p in mit_core)
    assert not any(p["name"] == "svglite" for p in mit_core)

    # Exact & case-insensitive package lookup
    gg = get_package("ggplot2")
    assert gg["repo"] == "CRAN" and gg["tier"] == "core"
    ch = get_package("complexheatmap")
    assert ch["name"] == "ComplexHeatmap" and ch["repo"] == "Bioconductor"
    with pytest.raises(KeyError):
        get_package("nonexistent_r_pkg_xyz")


def test_generate_install_plan_is_read_only_and_handles_cran_bioc_and_renv(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def _forbid_exec(*_args, **_kwargs):
        raise AssertionError("generate_install_plan must NEVER execute subprocesses")

    monkeypatch.setattr(subprocess, "run", _forbid_exec)

    # Standard CRAN + Bioconductor plan
    plan_genomics = generate_install_plan(tiers=["core", "genomics_omics"], use_renv=False)
    assert "install_dependencies_silently = FALSE" in plan_genomics
    assert "install.packages(" in plan_genomics
    assert "BiocManager::install(" in plan_genomics
    assert '"ggplot2"' in plan_genomics
    assert '"ComplexHeatmap"' in plan_genomics
    assert '"plotgardener"' in plan_genomics

    # Domain-filtered plan auto-includes core unless disabled
    plan_ml = generate_install_plan(domains=["causal-inference"], use_renv=False)
    assert '"ggdag"' in plan_ml
    assert '"ggplot2"' in plan_ml

    # renv plan uses renv::install with bioc:: prefix for Bioconductor packages
    plan_renv = generate_install_plan(tiers=["phylogenetics_bio"], use_renv=True)
    assert "renv::install(" in plan_renv
    assert '"bioc::ggtree"' in plan_renv
    assert '"ggplot2"' in plan_renv

    # Unknown tier raises ValueError
    with pytest.raises(ValueError, match="Unknown R package tier"):
        generate_install_plan(tiers=["not_a_real_tier"])


# ---------------------------------------------------------------------------
# 2. Offline runtime detection & runner tests (mocked Rscript / subprocess)
# ---------------------------------------------------------------------------


def test_detect_r_runtime_missing_rscript_graceful_with_renv_lock(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    lock_file = tmp_path / "renv.lock"
    lock_content = json.dumps({"R": {"Version": "4.3.3"}, "Packages": {}})
    lock_file.write_text(lock_content, encoding="utf-8")
    expected_sha = hashlib.sha256(lock_file.read_bytes()).hexdigest()

    monkeypatch.setattr("scifig.r.runtime.shutil.which", lambda _name: None)
    info = detect_r_runtime(project_root=tmp_path)
    assert isinstance(info, RRuntimeInfo)
    assert info.available is False
    assert info.rscript_path is None
    assert info.renv_detected is True
    assert info.renv_active is False
    assert info.renv_lock_sha256 == expected_sha
    assert info.error and "Rscript" in info.error


def test_detect_r_runtime_single_batched_probe_parses_noisy_renv_stdout(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    (tmp_path / "renv.lock").write_text("{}", encoding="utf-8")
    calls: list[list[str]] = []

    probe_payload = {
        "r_version": "4.3.3",
        "r_version_string": "R version 4.3.3 (2024-02-29)",
        "platform": "x86_64-pc-linux-gnu",
        "lib_paths": [str(tmp_path / "renv/library"), "/usr/lib/R/library"],
        "renv_active": True,
        "capabilities": {"cairo": True, "png": True, "tiff": True, "svg": True},
        "fonts": {
            "Arial": {
                "path": "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
                "basename": "LiberationSans-Regular.ttf",
                "exact_family": False,
                "metric_compatible_arial": True,
            },
            "Liberation Sans": {
                "path": "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
                "basename": "LiberationSans-Regular.ttf",
                "exact_family": True,
                "metric_compatible_arial": True,
            },
        },
        "installed_packages": {"ggplot2": "3.5.1", "svglite": "2.1.3", "jsonlite": "1.8.8"},
    }

    def _fake_run(cmd, **_kwargs):
        calls.append(list(cmd))
        stdout = (
            "- Project loaded. [renv 1.0.7]\n"
            "__SCIFIG_PROBE_JSON_BEGIN__\n"
            + json.dumps(probe_payload)
            + "\n__SCIFIG_PROBE_JSON_END__\n"
        )
        return SimpleNamespace(returncode=0, stdout=stdout, stderr="")

    monkeypatch.setattr("scifig.r.runtime.shutil.which", lambda _name: "/usr/bin/Rscript")
    monkeypatch.setattr("scifig.r.runtime.subprocess.run", _fake_run)

    info = detect_r_runtime(project_root=tmp_path, use_renv=True)
    assert len(calls) == 1  # Strictly single batched probe!
    assert "--no-save" in calls[0] and "--vanilla" not in calls[0]
    assert info.available is True
    assert info.r_version == "4.3.3"
    assert info.r_version_tuple == (4, 3, 3)
    assert info.renv_detected is True
    assert info.renv_active is True
    assert info.capabilities["cairo"] is True
    assert info.has_package("ggplot2") is True
    assert info.missing_packages(["ggplot2", "ggsurvfit"]) == ["ggsurvfit"]


def test_detect_r_runtime_handles_timeout_gracefully(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def _timeout_run(cmd, **_kwargs):
        raise subprocess.TimeoutExpired(cmd=cmd, timeout=5)

    monkeypatch.setattr("scifig.r.runtime.shutil.which", lambda _name: "/usr/bin/Rscript")
    monkeypatch.setattr("scifig.r.runtime.subprocess.run", _timeout_run)

    info = detect_r_runtime(project_root=tmp_path, timeout=5)
    assert info.available is False
    assert info.error and "timed out" in info.error.lower()


def test_detect_r_runtime_non_renv_preserves_renviron_flags(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[list[str]] = []

    def _fake_run(cmd, **_kwargs):
        calls.append(list(cmd))
        payload = {
            "r_version": "4.3.3",
            "r_version_string": "R version 4.3.3",
            "platform": "x86_64-pc-linux-gnu",
            "lib_paths": ["/home/user/R/library", "/usr/lib/R/library"],
            "renv_active": False,
            "capabilities": {"cairo": True},
            "fonts": {},
            "installed_packages": {"ggplot2": "3.5.1", "consort": "1.2.2"},
        }
        stdout = (
            "__SCIFIG_PROBE_JSON_BEGIN__\n"
            + json.dumps(payload)
            + "\n__SCIFIG_PROBE_JSON_END__\n"
        )
        return SimpleNamespace(returncode=0, stdout=stdout, stderr="")

    monkeypatch.setattr("scifig.r.runtime.shutil.which", lambda _name: "/usr/bin/Rscript")
    monkeypatch.setattr("scifig.r.runtime.subprocess.run", _fake_run)

    info = detect_r_runtime(project_root=tmp_path, use_renv=True)
    assert len(calls) == 1
    assert "--vanilla" not in calls[0]
    assert calls[0][:5] == [
        "/usr/bin/Rscript",
        "--no-save",
        "--no-restore",
        "--no-site-file",
        "--no-init-file",
    ]
    assert info.available is True
    assert info.has_package("consort") is True


def test_run_r_script_env_injection_and_rplots_pdf_guard(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    script = tmp_path / "plot.R"
    script.write_text("# mock R script\n", encoding="utf-8")
    tokens = resolve_style_tokens(purpose="manuscript", domain_profile="biomedical")
    ctx = write_r_context(tokens, tmp_path / "r_ctx")

    captured_env: dict[str, str] = {}
    captured_cmd: list[str] = []

    def _fake_ok_run(cmd, **kwargs):
        captured_cmd.extend(cmd)
        captured_env.update(kwargs.get("env") or {})
        return SimpleNamespace(returncode=0, stdout="ok\n", stderr="")

    monkeypatch.setattr("scifig.r.runner.shutil.which", lambda _name: "/usr/bin/Rscript")
    monkeypatch.setattr("scifig.r.runner.subprocess.run", _fake_ok_run)

    res = run_r_script(
        script,
        tokens_path=ctx["tokens_path"],
        args=("--flag", "val"),
        cwd=tmp_path,
        env_extra={"CUSTOM_VAR": "123"},
    )
    assert isinstance(res, RRunResult)
    assert res.ok is True
    assert "--vanilla" not in captured_cmd
    assert captured_cmd[:5] == [
        "/usr/bin/Rscript",
        "--no-save",
        "--no-restore",
        "--no-site-file",
        "--no-init-file",
    ]
    assert "--flag" in captured_cmd and "val" in captured_cmd
    assert captured_env["SCIFIG_TOKENS_PATH"] == str(Path(ctx["tokens_path"]).resolve())
    assert Path(captured_env["SCIFIG_THEME_R"]).name == "scifig_theme.R"
    assert captured_env["SCIFIG_FONT_FAMILY"] == tokens.typography["resolved_family"]
    assert captured_env["CUSTOM_VAR"] == "123"

    # Simulate stray Rplots.pdf created by a leaky script
    def _fake_leaky_run(_cmd, **kwargs):
        run_cwd = Path(kwargs.get("cwd") or tmp_path)
        (run_cwd / "Rplots.pdf").write_bytes(b"%PDF-1.4\n")
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    monkeypatch.setattr("scifig.r.runner.subprocess.run", _fake_leaky_run)
    with pytest.raises(RScriptExecutionError, match="Rplots.pdf"):
        run_r_script(script, cwd=tmp_path, forbid_rplots_pdf=True)
    # Stray Rplots.pdf must have been cleaned up!
    assert not (tmp_path / "Rplots.pdf").exists()

    # With forbid_rplots_pdf=False it reports the flag without raising
    res_allow = run_r_script(script, cwd=tmp_path, forbid_rplots_pdf=False)
    assert res_allow.rplots_pdf_created is True
    (tmp_path / "Rplots.pdf").unlink(missing_ok=True)


def test_bridge_materialize_theme_and_env_snapshot(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    out_theme = materialize_r_theme(tmp_path / "vendor" / "scifig_theme.R")
    assert out_theme.is_file()
    assert out_theme.read_text(encoding="utf-8") == resource_text("r/scifig_theme.R")

    fake_info = RRuntimeInfo(
        available=True,
        rscript_path="/usr/bin/Rscript",
        r_version="4.3.3",
        r_version_tuple=(4, 3, 3),
        platform="x86_64-pc-linux-gnu",
        lib_paths=("/usr/lib/R/library",),
        capabilities={"cairo": True},
        fonts={"Liberation Sans": {"exact_family": True, "metric_compatible_arial": True}},
        installed_packages={"ggplot2": "3.5.1", "svglite": "2.1.3"},
    )
    monkeypatch.setattr("scifig.r.bridge.detect_r_runtime", lambda **_kw: fake_info)
    snap = capture_r_environment(packages=["ggplot2", "svglite", "ggsurvfit"])
    assert snap["available"] is True
    assert snap["packages"] == {"ggplot2": "3.5.1", "svglite": "2.1.3", "ggsurvfit": None}
    assert snap["missing_packages"] == ["ggsurvfit"]
    assert len(snap["snapshot_sha256"]) == 64


def test_r_cli_subcommands_offline(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    # 1. catalog JSON and --human
    assert r_cli_main(["r", "catalog", "--tier", "clinical_oncology"]) == 0
    cat_json = json.loads(capsys.readouterr().out)
    assert cat_json["count"] > 0
    assert all(p["tier"] == "clinical_oncology" for p in cat_json["packages"])

    assert r_cli_main(["r", "catalog", "--repo", "Bioconductor", "--human"]) == 0
    human_out = capsys.readouterr().out
    assert "ComplexHeatmap" in human_out

    # 2. install-plan stdout and --out
    assert r_cli_main(["r", "install-plan", "--tiers", "core", "phylogenetics_bio", "--renv"]) == 0
    plan_out = capsys.readouterr().out
    assert "renv::install(" in plan_out
    assert '"bioc::ggtree"' in plan_out

    plan_file = tmp_path / "install_r_pkgs.R"
    assert r_cli_main(["r", "install-plan", "--tiers", "core", "--out", str(plan_file)]) == 0
    capsys.readouterr()
    assert plan_file.is_file()
    assert "install.packages(" in plan_file.read_text(encoding="utf-8")

    # 3. init-theme
    theme_out = tmp_path / "scifig_theme.R"
    assert r_cli_main(["r", "init-theme", "--out", str(theme_out)]) == 0
    init_res = json.loads(capsys.readouterr().out)
    assert init_res["ok"] is True
    assert theme_out.is_file()

    # 4. doctor (mocked missing Rscript -> exit 2; mocked partial packages -> 0 normal, 2 strict)
    monkeypatch.setattr(
        "scifig.r.cli.detect_r_runtime",
        lambda **_kw: RRuntimeInfo(available=False, error="Rscript missing"),
    )
    assert r_cli_main(["r", "doctor"]) == 2
    doc_miss = json.loads(capsys.readouterr().out)
    assert doc_miss["ok"] is False

    partial_info = RRuntimeInfo(
        available=True,
        rscript_path="/usr/bin/Rscript",
        r_version="4.3.3",
        r_version_tuple=(4, 3, 3),
        capabilities={"cairo": True},
        fonts={"Liberation Sans": {"exact_family": True, "metric_compatible_arial": True}},
        installed_packages={"ggplot2": "3.5.1"},
    )
    monkeypatch.setattr("scifig.r.cli.detect_r_runtime", lambda **_kw: partial_info)
    assert r_cli_main(["r", "doctor", "--tiers", "core"]) == 0
    doc_warn = json.loads(capsys.readouterr().out)
    assert "svglite" in doc_warn["missing"]
    assert r_cli_main(["r", "doctor", "--tiers", "core", "--strict"]) == 2
    capsys.readouterr()
    assert r_cli_main(["r", "doctor", "--tiers", "core", "--human"]) == 0
    assert "R Doctor" in capsys.readouterr().out

    # 5. env-snapshot
    monkeypatch.setattr("scifig.r.bridge.detect_r_runtime", lambda **_kw: partial_info)
    assert r_cli_main(["r", "env-snapshot", "--packages", "ggplot2"]) == 0
    snap = json.loads(capsys.readouterr().out)
    assert snap["packages"]["ggplot2"] == "3.5.1"

    # Verify register_r_subparser + dispatch_r interface
    import argparse

    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command", required=True)
    register_r_subparser(sub)
    parsed = parser.parse_args(["r", "catalog", "--tier", "core"])
    assert dispatch_r(parsed) == 0
    capsys.readouterr()


# ---------------------------------------------------------------------------
# 3. Live R integration tests (guarded by @pytest.mark.requires_r)
# ---------------------------------------------------------------------------


@pytest.mark.requires_r("ggplot2", "svglite", "jsonlite", "systemfonts")
def test_live_r_runtime_and_scifig_theme_svg_export(tmp_path: Path) -> None:
    info = detect_r_runtime(project_root=tmp_path)
    assert info.available is True
    assert info.r_version is not None
    assert info.has_package("ggplot2")
    assert info.has_package("svglite")
    assert info.has_package("jsonlite")
    assert info.has_package("systemfonts")
    assert info.capabilities.get("cairo") is True
    assert any(
        f.get("metric_compatible_arial") for f in info.fonts.values() if isinstance(f, dict)
    )

    tokens = resolve_style_tokens(
        purpose="manuscript",
        domain_profile="biomedical",
        width_mm=120.0,
        height_mm=75.0,
        transparent=True,
    )
    ctx = write_r_context(tokens, tmp_path / "ctx")
    out_svg = tmp_path / "live_panel.svg"

    script = tmp_path / "render_live.R"
    script.write_text(
        f"""
source(Sys.getenv("SCIFIG_THEME_R"))
tok <- scifig_load_tokens()
df <- data.frame(
  group = factor(c("Control", "Treatment"), levels = c("Control", "Treatment")),
  score = c(4.2, 7.9)
)
p <- ggplot2::ggplot(df, ggplot2::aes(x = group, y = score, fill = group)) +
  ggplot2::geom_col(width = 0.55) +
  scale_fill_scifig(tokens = tok) +
  theme_scifig(tok) +
  ggplot2::labs(x = "Cohort", y = "Response (AU)")

scifig_save_svg(p, {json.dumps(str(out_svg))}, tokens = tok, bg = "transparent")
""",
        encoding="utf-8",
    )

    res = run_r_script(
        script,
        tokens_path=ctx["tokens_path"],
        cwd=tmp_path,
        forbid_rplots_pdf=True,
    )
    assert res.ok is True
    assert not (tmp_path / "Rplots.pdf").exists()
    assert out_svg.is_file()

    svg_text = out_svg.read_text(encoding="utf-8")
    root = ET.fromstring(svg_text)
    vb = [float(x) for x in root.attrib["viewBox"].split()]
    assert vb[2] == pytest.approx(tokens.geometry["width_pt"], abs=0.5)
    assert vb[3] == pytest.approx(tokens.geometry["height_pt"], abs=0.5)
    # Editable <text> nodes must exist
    texts = [el.text for el in root.iter() if el.tag.endswith("text") and el.text]
    assert any("Response (AU)" in t for t in texts)
    # Full-canvas opaque background rect must have been stripped for transparent composition
    assert '<rect width="100%" height="100%"' not in svg_text


@pytest.mark.requires_r("ggplot2", "svglite")
def test_live_r_runner_catches_and_cleans_stray_rplots_pdf(tmp_path: Path) -> None:
    leaky = tmp_path / "leaky.R"
    leaky.write_text("plot(1:5, 1:5)\n", encoding="utf-8")
    with pytest.raises(RScriptExecutionError, match="Rplots.pdf"):
        run_r_script(leaky, cwd=tmp_path, forbid_rplots_pdf=True)
    assert not (tmp_path / "Rplots.pdf").exists()


@pytest.mark.requires_r("ggplot2", "svglite")
def test_live_r_doctor_and_env_snapshot(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    rc = r_cli_main(["r", "doctor", "--tiers", "core", "--project-root", str(tmp_path)])
    assert rc == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["runtime"]["available"] is True
    assert "ggplot2" in payload["installed"]
    assert "svglite" in payload["installed"]

    snap = capture_r_environment(packages=["ggplot2", "svglite"], project_root=tmp_path)
    assert snap["available"] is True
    assert snap["packages"]["ggplot2"] is not None
    assert snap["packages"]["svglite"] is not None
    assert snap["missing_packages"] == []


@pytest.mark.requires_r("consort")
def test_live_r_doctor_detects_user_library_consort(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    rc = r_cli_main(["r", "doctor", "--packages", "consort", "--strict", "--project-root", str(tmp_path)])
    assert rc == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["ok"] is True
    assert "consort" in payload["installed"]
    assert payload["missing"] == []

