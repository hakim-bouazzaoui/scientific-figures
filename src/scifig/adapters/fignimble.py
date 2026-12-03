"""Plan an optional headless Fignimble composite; source files are never rewritten."""
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

from ..fignimble_journals import resolve_journal_preset
from ..palette import canonical_palette_sha256, load_paper_palette, normalize_paper_palette
from ..resource_loader import load_domain_profile
from .base import adapter_plan


def _load_palette_config(palette_path: str | Path, source: Path) -> dict[str, Any]:
    candidate = Path(palette_path)
    if not candidate.is_absolute() and not candidate.is_file():
        sibling = source.parent / candidate
        if sibling.is_file():
            candidate = sibling
    if not candidate.is_file():
        raise FileNotFoundError(f"Palette file not found: {palette_path}")
    resolved = candidate.resolve()
    palette = load_paper_palette(resolved)
    normalized = normalize_paper_palette(palette)
    return {
        "path": str(resolved),
        "palette_id": palette["palette_id"],
        "paper_id": palette["paper_id"],
        "status": palette["status"],
        "palette_sha256": canonical_palette_sha256(palette),
        "semantic": normalized["semantic"],
    }


def plan(spec: dict[str, Any], out_dir: str | Path) -> dict[str, Any]:
    inputs = spec.get("inputs") or {}
    options = spec.get("options") or {}
    raw_source = inputs.get("figure") or inputs.get("script") or ""
    source = Path(raw_source).resolve()
    if source.suffix != ".py" or not source.is_file():
        raise ValueError("Fignimble requires inputs.figure: an existing trusted native Python figure file")
    output = Path(spec["output"]["path"]).resolve()
    if output.suffix.lower() not in {".pdf", ".svg", ".png", ".tif", ".tiff", ".eps", ".jpg", ".jpeg"}:
        raise ValueError("Unsupported Fignimble export suffix")
    domain_profile = options.get("domain_profile")
    if domain_profile is not None:
        load_domain_profile(domain_profile)
        domain_profile = domain_profile.strip()
    root = Path(out_dir).resolve()
    root.mkdir(parents=True, exist_ok=True)
    settings = {
        "source": str(source),
        "output": str(output),
        "dpi": spec["output"].get("dpi") or 600,
        "dark": bool(options.get("dark", False)),
        "transparent": bool(options.get("transparent", False)),
        "strict": bool(options.get("strict_preflight", False)),
        "report": str(root / "fignimble-info.json"),
        "geometry": str(root / "fignimble-geometry.json"),
        "width_in": spec["output"].get("width_in"),
        "height_in": spec["output"].get("height_in"),
        "domain_profile": domain_profile,
        "journal": None,
        "palette": None,
        "style_overrides": options.get("style_overrides") or {},
        "panel_ids": options.get("panel_ids") or {},
        "alignment_groups": options.get("alignment_groups") or [],
    }
    if options.get("project_dir"):
        settings["project_dir"] = str(Path(options["project_dir"]).resolve())
    if options.get("palette_path"):
        settings["palette"] = _load_palette_config(options["palette_path"], source)
    if options.get("journal"):
        try:
            settings["journal"] = resolve_journal_preset(options["journal"])
        except KeyError:
            if not options.get("journal_profile"):
                raise
    if options.get("journal_profile"):
        profile = json.loads(Path(options["journal_profile"]).read_text(encoding="utf-8"))
        from ..journal import validate_journal_profile
        if any(f["severity"] == "error" for f in validate_journal_profile(profile)):
            raise ValueError("Invalid journal profile")
        settings["journal_profile"] = profile
        if options.get("journal") and not settings["journal"] and profile["journal"].casefold() != options["journal"].casefold():
            raise ValueError("Unknown journal name must match the supplied profile")
        if not settings["journal"] and profile["status"] != "verified":
            raise ValueError("Unknown journal requires a verified profile")
        if settings["journal"] and profile["journal"].casefold() != settings["journal"]["preset"]["name"].casefold():
            raise ValueError("Journal profile and preset disagree")
    config = root / "fignimble-run.json"
    config.write_text(json.dumps(settings, indent=2) + "\n", encoding="utf-8")
    return adapter_plan(
        renderer_id="fignimble",
        figure_type=spec["figure_type"],
        output_path=output,
        command=[sys.executable, "-m", "scifig.fignimble_runner", str(config)],
        generated_files=[config],
        dependencies=[{"kind": "python-module", "name": "fignimble"}],
        notes=[
            "Native figure source and panel code remain canonical; no GUI or installation is launched.",
            "A journal override changes style, not existing geometry. Specify dimensions as expectations, not automatic resizing.",
            "Inspect report, final-size rendering, scientific provenance and source assets; warnings remain advisory by default.",
        ],
        analysis={
            "domain_profile": settings["domain_profile"],
            "journal": settings["journal"],
            "journal_profile": settings.get("journal_profile"),
            "palette": settings["palette"],
            "transparent": settings["transparent"],
        },
    )
