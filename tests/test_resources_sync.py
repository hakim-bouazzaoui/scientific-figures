from __future__ import annotations

import json
from pathlib import Path

import yaml

from scifig.resource_loader import resource_json, resource_yaml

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
    ):
        disk = json.loads((ROOT / "schemas" / name).read_text(encoding="utf-8"))
        assert disk == resource_json(name)


def test_style_mirrors_match_packaged_resources() -> None:
    house = yaml.safe_load((ROOT / "styles" / "house-figures4papers.yaml").read_text(encoding="utf-8"))
    assert house == resource_yaml("house-figures4papers.yaml")
    for purpose in ("manuscript", "slides", "poster", "web"):
        disk = yaml.safe_load((ROOT / "styles" / "medium" / f"{purpose}.yaml").read_text(encoding="utf-8"))
        assert disk == resource_yaml(f"medium/{purpose}.yaml")


def test_template_catalog_mirror_matches_packaged_resource() -> None:
    disk = json.loads((ROOT / "templates" / "catalog.json").read_text(encoding="utf-8"))
    assert disk == resource_json("template_catalog.json")
