"""Plan Manimble decks and convert existing portable .manimble packages.

Authoring/editing is deliberately a macOS GUI handoff. The platform-independent
manimbler CLI can convert *packaged* decks, but cannot author slides or export
PowerPoint/Keynote itself.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

from .base import adapter_plan
from ..assets import load_asset_manifest
from ..palette import canonical_palette_sha256, load_paper_palette
from ..qc import sha256_file


def _candidate_roots(raw_target: str | Path) -> list[Path]:
    target = Path(str(raw_target))
    if not target.exists() and not target.parent.exists():
        return []
    base = target.resolve() if target.is_dir() else target.resolve().parent
    roots: list[Path] = []
    for candidate in (base, base.parent, base.parent.parent):
        if candidate not in roots:
            roots.append(candidate)
    return roots


def _discover_shared_provenance(
    target_ref: str | Path,
    options: dict[str, Any],
) -> dict[str, Any]:
    roots = _candidate_roots(target_ref)

    palette_file: Path | None = None
    if options.get("palette_path"):
        cand = Path(str(options["palette_path"]))
        if not cand.is_file():
            raise FileNotFoundError(f"Palette file not found: {cand}")
        palette_file = cand.resolve()
    else:
        for base in roots:
            cand = base / "paper-palette.yaml"
            if cand.is_file():
                palette_file = cand.resolve()
                break

    palette_record: dict[str, Any] | None = None
    if palette_file is not None:
        palette = load_paper_palette(palette_file)
        palette_record = {
            "path": str(palette_file),
            "palette_id": palette["palette_id"],
            "paper_id": palette["paper_id"],
            "status": palette["status"],
            "sha256": canonical_palette_sha256(palette),
        }

    bc_file: Path | None = None
    if options.get("biocartoon_manifest"):
        cand = Path(str(options["biocartoon_manifest"]))
        if not cand.is_file():
            raise FileNotFoundError(f"BioCartoon manifest not found: {cand}")
        bc_file = cand.resolve()
    else:
        for base in roots:
            cand = base / ".scifig" / "assets" / "biocartoon.json"
            if cand.is_file():
                bc_file = cand.resolve()
                break

    bc_record: dict[str, Any] | None = None
    if bc_file is not None:
        bc_payload = load_asset_manifest(bc_file)
        assets = bc_payload.get("assets") or []
        bc_record = {
            "path": str(bc_file),
            "provider": bc_payload.get("provider"),
            "asset_count": len(assets),
            "asset_ids": [str(item["id"]) for item in assets if item.get("id")],
            "sha256": sha256_file(bc_file),
        }

    return {
        "paper_palette": palette_record,
        "biocartoon_manifest": bc_record,
    }


def plan(spec: dict[str, Any], out_dir: str | Path) -> dict[str, Any]:
    inputs = spec.get("inputs") or {}
    options = spec.get("options") or {}
    deck = inputs.get("deck")
    package = inputs.get("package")
    if bool(deck) == bool(package):
        raise ValueError("Manimble requires exactly one of inputs.deck (editor handoff) or inputs.package (.manimble conversion)")

    output = str(spec["output"]["path"])
    fmt = Path(output).suffix.lower().lstrip(".")
    command: list[str] | None = None
    dependencies: list[dict[str, str]] = []
    mode = "edit-in-macos-app"
    if package:
        if Path(str(package)).suffix.lower() != ".manimble":
            raise ValueError("inputs.package must point to an existing or planned .manimble archive")
        if fmt not in {"mp4", "pdf", "html"}:
            raise ValueError("manimbler converts portable packages to .mp4, .pdf or .html only; use the macOS app for PPTX/Keynote")
        mode = "convert-package"
        command = ["manimbler", "--convert", str(package), "--to", fmt, "--output", output]
        if options.get("slides") is not None:
            command.extend(["--slides", str(options["slides"])])
        if fmt == "mp4":
            if "hold" in options:
                hold = options["hold"]
                if isinstance(hold, bool) or not isinstance(hold, (int, float)) or hold < 0:
                    raise ValueError("options.hold must be a non-negative number of seconds")
                command.extend(["--hold", str(hold)])
            if "fps" in options:
                fps = options["fps"]
                if isinstance(fps, bool) or not isinstance(fps, int) or fps < 1:
                    raise ValueError("options.fps must be a positive integer")
                command.extend(["--fps", str(fps)])
        if options.get("force", False):
            command.append("--force")
        dependencies = [{"kind": "executable", "name": "manimbler"}]
        if fmt == "mp4":
            dependencies.append({"kind": "executable", "name": "ffmpeg"})

    shared_provenance = _discover_shared_provenance(deck or package, options)
    root = Path(out_dir)
    root.mkdir(parents=True, exist_ok=True)
    handoff_path = root / "manimble-handoff.yaml"
    handoff = {
        "schema_version": 1,
        "upstream": "https://github.com/pachterlab/Manimble",
        "documentation": "https://pachterlab.github.io/Manimble/",
        "mode": mode,
        "scientific_goal": options.get("scientific_goal"),
        "figure_type": spec["figure_type"],
        "inputs": inputs,
        "output": spec["output"],
        "shared_provenance": shared_provenance,
        "notes": spec.get("notes", []),
        "rules": [
            "Keep Figure Contracts, scientific data, exclusions, transformations and statistics canonical in scientific-figures.",
            "Keep the editable Manim/Manim Slides Python deck and order.txt; do not use exported slides as the canonical source.",
            "The Manimble desktop editor requires macOS 13+; always Save to Original before leaving the working copy.",
            "When using BioCartoon icons, preserve original per-asset licenses, credits and local file hashes.",
            "Run visual and scientific review for every rendered slide/build; separately check final PowerPoint and video exports.",
            "Do not assume PowerPoint/Keynote exports preserve animations or fully editable graphics.",
            "Never silently install Manimble, Manim, ffmpeg, BioCartoon or other external tools.",
        ],
    }
    handoff_path.write_text(yaml.safe_dump(handoff, sort_keys=False, allow_unicode=True), encoding="utf-8")
    notes = [
        "Manimble is an optional external presentation editor; this adapter does not author or launch the GUI.",
        "Use the GUI to edit a Python deck, package it to .manimble, or export PPTX/Keynote.",
    ]
    if shared_provenance.get("paper_palette") or shared_provenance.get("biocartoon_manifest"):
        notes.append("Linked shared paper-palette.yaml and/or BioCartoon asset provenance in manimble-handoff.yaml.")
    if package:
        notes.append("The command converts an already packaged deck; PDF/HTML additionally need Manim Slides installed.")
    else:
        notes.append("Open the deck in Manimble on macOS 13+ and export from the application after visual review.")
    return adapter_plan(
        renderer_id="manimble",
        figure_type=str(spec["figure_type"]),
        output_path=output,
        command=command,
        generated_files=[handoff_path],
        dependencies=dependencies,
        notes=notes,
    )
