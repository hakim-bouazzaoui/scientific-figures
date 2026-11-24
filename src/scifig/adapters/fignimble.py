"""Plan an optional headless Fignimble composite; source files are never rewritten."""
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

from .base import adapter_plan
from ..fignimble_journals import resolve_journal_preset


def plan(spec: dict[str, Any], out_dir: str | Path) -> dict[str, Any]:
    inputs = spec.get("inputs") or {}
    options = spec.get("options") or {}
    source = Path(inputs.get("figure") or "").resolve()
    if source.suffix != ".py" or not source.is_file():
        raise ValueError("Fignimble requires inputs.figure: an existing trusted native Python figure file")
    output = Path(spec["output"]["path"]).resolve()
    if output.suffix.lower() not in {".pdf", ".svg", ".png", ".tif", ".tiff", ".eps", ".jpg", ".jpeg"}:
        raise ValueError("Unsupported Fignimble export suffix")
    root = Path(out_dir).resolve()
    root.mkdir(parents=True, exist_ok=True)
    settings = {"source": str(source), "output": str(output), "dpi": spec["output"].get("dpi") or 600,
                "dark": bool(options.get("dark", False)), "strict": bool(options.get("strict_preflight", False)),
                "report": str(root / "fignimble-info.json"), "geometry": str(root / "fignimble-geometry.json"),
                "width_in": spec["output"].get("width_in"), "height_in": spec["output"].get("height_in"),
                "journal": None, "style_overrides": options.get("style_overrides") or {},
                "panel_ids": options.get("panel_ids") or {}, "alignment_groups": options.get("alignment_groups") or []}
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
    return adapter_plan(renderer_id="fignimble", figure_type=spec["figure_type"], output_path=output,
                        command=[sys.executable, "-m", "scifig.fignimble_runner", str(config)],
                        generated_files=[config], dependencies=[{"kind": "python-module", "name": "fignimble"}],
                        notes=["Native figure source and panel code remain canonical; no GUI or installation is launched.",
                               "A journal override changes style, not existing geometry. Specify dimensions as expectations, not automatic resizing.",
                               "Inspect report, final-size rendering, scientific provenance and source assets; warnings remain advisory by default."],
                        analysis={"journal": settings["journal"], "journal_profile": settings.get("journal_profile")})
