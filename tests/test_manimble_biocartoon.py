"""Optional Manimble and BioCartoon integrations use no network in tests."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
import yaml

from scifig.adapters import plan_adapter
from scifig.assets import audit_asset_manifest, load_asset_manifest, register_biocartoon_asset
from scifig.cli import main
from scifig.registry import route_renderer


def spec(tmp_path: Path, *, deck=None, package=None, ext="mp4", options=None):
    inputs = {"deck": deck} if deck else {"package": package}
    return {
        "schema_version": 1,
        "renderer_id": "manimble",
        "figure_type": "animated-scientific-presentation",
        "inputs": inputs,
        "output": {"path": str(tmp_path / f"talk.{ext}")},
        "options": options or {},
    }


def test_manimble_route_is_optional_not_default_for_ordinary_plots():
    assert route_renderer("roc")["selected"]["id"] == "matplotlib"
    assert route_renderer("animated-scientific-presentation")["selected"]["id"] == "manimble"


def test_manimble_deck_handoff_only(tmp_path: Path):
    plan = plan_adapter(spec(tmp_path, deck="decks/presentation", ext="pptx"), tmp_path / "plan")
    assert plan["command"] is None
    assert plan["executed"] is False
    handoff = yaml.safe_load(Path(plan["generated_files"][0]).read_text(encoding="utf-8"))
    assert handoff["mode"] == "edit-in-macos-app"
    assert handoff["inputs"]["deck"] == "decks/presentation"


def test_manimble_package_conversion_is_plan_first(tmp_path: Path):
    plan = plan_adapter(
        spec(tmp_path, package="talk.manimble", options={"slides": "1-3,7", "fps": 24, "hold": 0}),
        tmp_path / "plan",
    )
    assert plan["command"] == [
        "manimbler", "--convert", "talk.manimble", "--to", "mp4", "--output",
        str(tmp_path / "talk.mp4"), "--slides", "1-3,7", "--hold", "0", "--fps", "24",
    ]
    assert plan["executed"] is False
    assert "ffmpeg" in {d["name"] for d in plan["dependencies"]}


def test_manimble_rejects_unsupported_or_ambiguous_package(tmp_path: Path):
    with pytest.raises(ValueError, match="only"):
        plan_adapter(spec(tmp_path, package="talk.manimble", ext="pptx"), tmp_path / "plan")
    with pytest.raises(ValueError, match="exactly one"):
        plan_adapter({**spec(tmp_path, deck="deck"), "inputs": {"deck": "deck", "package": "talk.manimble"}}, tmp_path / "plan")


def test_biocartoon_metadata_registration_and_credit(tmp_path: Path):
    icon = tmp_path / "BA001505.svg"
    icon.write_text('<svg xmlns="http://www.w3.org/2000/svg"></svg>', encoding="utf-8")
    metadata = tmp_path / "asset.json"
    metadata.write_text(json.dumps({
        "id": "BA001505",
        "title": "Neuron",
        "source": "bioart",
        "source_name": "NIAID NIH BioArt Source",
        "author": "Example Author",
        "license": "PD",
        "credit": "Example Author, NIAID NIH BioArt Source, public domain",
        "source_url": "https://bioart.niaid.nih.gov/bioart/505",
        "svg_url": "https://assets.biocartoon.com/bioart/505.svg",
        "url": "https://assets.biocartoon.com/bioart/505.png",
        "category": "Cells and Organelles",
        "tags": ["neuron", "nervous system"],
    }), encoding="utf-8")
    manifest = tmp_path / "biocartoon.json"
    assert main([
        "assets", "biocartoon-register", "--manifest", str(manifest),
        "--metadata", str(metadata), "--file", str(icon), "--used-in", "fig2",
    ]) == 0
    payload = load_asset_manifest(manifest)
    assert payload["provider"] == "biocartoon"
    assert len(payload["assets"]) == 1
    record = payload["assets"][0]
    assert record["id"] == "biocartoon:BA001505"
    assert record["credit"].startswith("Example Author")
    assert record["license"] == "PD"
    assert record["source_collection"] == "bioart"
    assert record["used_in"] == ["fig2"]
    assert len(record["sha256"]) == 64
    assert audit_asset_manifest(payload) == []
    # Re-registration replaces the same icon rather than duplicating it.
    register_biocartoon_asset(manifest, metadata_path=metadata, local_file=icon, used_in=["fig3"])
    assert len(load_asset_manifest(manifest)["assets"]) == 1


def test_biocartoon_modification_requires_note(tmp_path: Path):
    icon = tmp_path / "a.png"
    icon.write_bytes(b"test")
    metadata = tmp_path / "asset.json"
    metadata.write_text(json.dumps({
        "id": "HI0001", "title": "Cell", "author": "A", "source": "healthicons",
        "credit": "A", "license": "CC0-1.0", "url": "https://example.com/a.png",
    }), encoding="utf-8")
    with pytest.raises(ValueError, match="modification_note"):
        register_biocartoon_asset(tmp_path / "assets.json", metadata_path=metadata, local_file=icon, modified=True)
