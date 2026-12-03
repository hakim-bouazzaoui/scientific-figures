from __future__ import annotations

import json
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest
import yaml
from jsonschema import Draft202012Validator

from scifig.resource_loader import load_domain_profile, resource_json, resource_yaml

ROOT = Path(__file__).resolve().parents[1]


def test_registry_mirror_matches_packaged_resource() -> None:
    disk = json.loads((ROOT / "assets" / "render_registry.json").read_text(encoding="utf-8"))
    assert disk == resource_json("render_registry.json")


def test_schema_mirrors_match_packaged_resources() -> None:
    for name in (
        "figure-contract.schema.json",
        "paper-palette.schema.json",
        "figure-manifest.schema.json",
        "render-spec.schema.json",
        "stats-result.schema.json",
    ):
        disk = json.loads((ROOT / "schemas" / name).read_text(encoding="utf-8"))
        packaged = resource_json(name)
        assert disk == packaged
        Draft202012Validator.check_schema(disk)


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
        assert "stats = [" in raw
        assert "survival = [" in raw
    else:
        parsed = tomllib.loads(raw)
        pkg_data = parsed["tool"]["setuptools"]["package-data"]["scifig.resources"]
        assert "domain/*.yaml" in pkg_data
        assert "*.json" in pkg_data
        extras = parsed["project"]["optional-dependencies"]
        assert any(dep.startswith("scipy") for dep in extras["stats"])
        assert any(dep.startswith("statsmodels") for dep in extras["stats"])
        assert any(dep.startswith("lifelines") for dep in extras["survival"])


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
    for required in (
        "scifig/plots/__init__.py",
        "scifig/plots/core.py",
        "scifig/plots/annotations.py",
        "scifig/plots/experimental.py",
        "scifig/plots/clinical.py",
        "scifig/plots/genomics.py",
        "scifig/stats/__init__.py",
        "scifig/stats/schema.py",
        "scifig/resources/stats-result.schema.json",
        "scifig/resources/domain/biomedical.yaml",
    ):
        assert required in names, f"Missing from wheel: {required}"
