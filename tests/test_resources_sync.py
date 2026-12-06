from __future__ import annotations

import json
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest
import yaml
from jsonschema import Draft202012Validator

from scifig.resource_loader import (
    load_domain_profile,
    resource_json,
    resource_text,
    resource_yaml,
)

ROOT = Path(__file__).resolve().parents[1]


def test_registry_mirror_matches_packaged_resource() -> None:
    disk = json.loads((ROOT / "assets" / "render_registry.json").read_text(encoding="utf-8"))
    assert disk == resource_json("render_registry.json")


def test_r_packages_registry_mirror_matches_packaged_resource() -> None:
    disk = json.loads((ROOT / "assets" / "r_packages_registry.json").read_text(encoding="utf-8"))
    assert disk == resource_json("r_packages_registry.json")


def test_schema_mirrors_match_packaged_resources() -> None:
    for name in (
        "figure-contract.schema.json",
        "paper-palette.schema.json",
        "figure-manifest.schema.json",
        "render-spec.schema.json",
        "stats-result.schema.json",
        "style-tokens.schema.json",
        "compose-spec.schema.json",
    ):
        disk = json.loads((ROOT / "schemas" / name).read_text(encoding="utf-8"))
        packaged = resource_json(name)
        assert disk == packaged
        Draft202012Validator.check_schema(disk)


def test_r_theme_mirror_matches_packaged_resource() -> None:
    disk = (ROOT / "r" / "scifig_theme.R").read_text(encoding="utf-8")
    assert disk == resource_text("r/scifig_theme.R")


def test_style_mirrors_match_packaged_resources() -> None:
    house = yaml.safe_load((ROOT / "styles" / "house-figures4papers.yaml").read_text(encoding="utf-8"))
    assert house == resource_yaml("house-figures4papers.yaml")
    for purpose in ("manuscript", "slides", "poster", "web"):
        disk = yaml.safe_load((ROOT / "styles" / "medium" / f"{purpose}.yaml").read_text(encoding="utf-8"))
        assert disk == resource_yaml(f"medium/{purpose}.yaml")
    for domain in ("biomedical",):
        disk = yaml.safe_load((ROOT / "styles" / "domain" / f"{domain}.yaml").read_text(encoding="utf-8"))
        assert disk == resource_yaml(f"domain/{domain}.yaml")
        assert disk == load_domain_profile(domain)


def test_template_catalog_mirror_matches_packaged_resource() -> None:
    disk = json.loads((ROOT / "templates" / "catalog.json").read_text(encoding="utf-8"))
    assert disk == resource_json("template_catalog.json")


def test_pyproject_declares_domain_package_data_and_stats_extras() -> None:
    raw = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    try:
        import tomllib
    except ModuleNotFoundError:  # Python 3.10 fallback
        assert '"domain/*.yaml"' in raw
        assert '"r/*.R"' in raw
        assert "stats = [" in raw
        assert "survival = [" in raw
        assert "compose = [" in raw
        assert "metro = [" in raw
    else:
        parsed = tomllib.loads(raw)
        pkg_data = parsed["tool"]["setuptools"]["package-data"]["scifig.resources"]
        assert "domain/*.yaml" in pkg_data
        assert "r/*.R" in pkg_data
        assert "*.json" in pkg_data
        extras = parsed["project"]["optional-dependencies"]
        assert any(dep.startswith("scipy") for dep in extras["stats"])
        assert any(dep.startswith("statsmodels") for dep in extras["stats"])
        assert any(dep.startswith("lifelines") for dep in extras["survival"])
        assert any(dep.startswith("cairosvg") for dep in extras["compose"])
        assert any(dep.startswith("resvg-py") for dep in extras["compose"])
        assert any(dep.startswith("nf-metro") for dep in extras["metro"])


def test_wheel_packages_plots_stats_schema_and_domain_profile(tmp_path: Path) -> None:
    pytest.importorskip("build")
    pytest.importorskip("setuptools")
    proc = subprocess.run(
        [
            sys.executable,
            "-m",
            "build",
            "--wheel",
            "--no-isolation",
            "--outdir",
            str(tmp_path),
            str(ROOT),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr or proc.stdout
    wheels = sorted(tmp_path.glob("scientific_figures-*.whl"))
    assert wheels, f"No wheel produced in {tmp_path}"
    with zipfile.ZipFile(wheels[-1]) as zf:
        names = set(zf.namelist())
    assert "scifig/plots.py" not in names
    assert "scifig/qc.py" not in names
    for required in (
        "scifig/tokens.py",
        "scifig/plots/__init__.py",
        "scifig/plots/core.py",
        "scifig/plots/annotations.py",
        "scifig/plots/experimental.py",
        "scifig/plots/clinical.py",
        "scifig/plots/genomics.py",
        "scifig/stats/__init__.py",
        "scifig/stats/schema.py",
        "scifig/qc/__init__.py",
        "scifig/qc/common.py",
        "scifig/qc/raster.py",
        "scifig/qc/pdf.py",
        "scifig/qc/svg.py",
        "scifig/qc/journal.py",
        "scifig/qc/color.py",
        "scifig/qc/contracts.py",
        "scifig/qc/editorial.py",
        "scifig/qc/parity.py",
        "scifig/qc/dispatch.py",
        "scifig/r/__init__.py",
        "scifig/r/packages.py",
        "scifig/r/runtime.py",
        "scifig/r/runner.py",
        "scifig/r/bridge.py",
        "scifig/r/cli.py",
        "scifig/compose/__init__.py",
        "scifig/compose/svg_dom.py",
        "scifig/compose/adapters.py",
        "scifig/compose/icons.py",
        "scifig/compose/anchors.py",
        "scifig/compose/canvas.py",
        "scifig/compose/export.py",
        "scifig/compose/spec.py",
        "scifig/compose/cli.py",
        "scifig/adapters/ggplot2_r.py",
        "scifig/adapters/consort_r.py",
        "scifig/adapters/ggalluvial_r.py",
        "scifig/adapters/ggsurvfit_r.py",
        "scifig/adapters/forestploter_r.py",
        "scifig/adapters/ggraph_r.py",
        "scifig/adapters/shapviz_r.py",
        "scifig/adapters/ggtree_r.py",
        "scifig/adapters/plotgardener_r.py",
        "scifig/adapters/gt_table_r.py",
        "scifig/adapters/nf_metro.py",
        "scifig/adapters/svg_compose.py",
        "scifig/resources/stats-result.schema.json",
        "scifig/resources/style-tokens.schema.json",
        "scifig/resources/compose-spec.schema.json",
        "scifig/resources/r_packages_registry.json",
        "scifig/resources/r/scifig_theme.R",
        "scifig/resources/domain/biomedical.yaml",
    ):
        assert required in names, f"Missing from wheel: {required}"
