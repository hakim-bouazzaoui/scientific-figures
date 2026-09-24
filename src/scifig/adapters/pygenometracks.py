"""Generate versionable pyGenomeTracks configuration and command plans."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from .base import adapter_plan


def _ini_value(value: Any) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (list, tuple)):
        return ", ".join(str(item) for item in value)
    return str(value)


def plan(spec: dict[str, Any], out_dir: str | Path) -> dict[str, Any]:
    inputs = spec.get("inputs") or {}
    tracks = inputs.get("tracks")
    if not isinstance(tracks, list) or not tracks:
        raise ValueError("pyGenomeTracks render requires inputs.tracks as a non-empty list")
    options = spec.get("options") or {}
    region = options.get("region")
    if not region:
        raise ValueError("pyGenomeTracks render requires options.region, e.g. chr7:55000000-55200000")

    out_root = Path(out_dir)
    out_root.mkdir(parents=True, exist_ok=True)
    ini = out_root / "tracks.ini"
    blocks: list[str] = []
    for index, track in enumerate(tracks, start=1):
        if not isinstance(track, dict):
            raise ValueError("each pyGenomeTracks track must be a mapping")
        section = str(track.get("section") or f"track_{index}")
        lines = [f"[{section}]"]
        for key, value in track.items():
            if key == "section" or value is None:
                continue
            lines.append(f"{key} = {_ini_value(value)}")
        blocks.append("\n".join(lines))
    ini.write_text("\n\n".join(blocks) + "\n", encoding="utf-8")

    output = Path(spec["output"]["path"])
    command = [
        "pyGenomeTracks",
        "--tracks",
        str(ini),
        "--region",
        str(region),
        "--outFileName",
        str(output),
    ]
    width = spec["output"].get("width_in")
    if width:
        command.extend(["--width", str(float(width) * 2.54)])
    dpi = spec["output"].get("dpi")
    if dpi:
        command.extend(["--dpi", str(int(dpi))])
    if options.get("trackLabelFraction") is not None:
        command.extend(["--trackLabelFraction", str(options["trackLabelFraction"])])

    return adapter_plan(
        renderer_id="pygenometracks",
        figure_type=str(spec["figure_type"]),
        output_path=output,
        command=command,
        generated_files=[ini],
        dependencies=[{"kind": "executable", "name": "pyGenomeTracks"}],
        notes=["tracks.ini is the versioned source of truth for this render plan."],
    )
