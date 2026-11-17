"""Optional agent-neutral bridge to BioCartoon's *real* catalog CLI.

Only an explicit acquire command downloads artwork. No background network calls,
dependency installation, app launch, or bulk catalog vendoring are performed.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

from .assets import register_biocartoon_asset


def _run_biocartoon(executable: str, arguments: list[str]) -> str:
    """Run the upstream CLI without a shell, preserving machine-readable output."""
    try:
        result = subprocess.run(
            [executable, *arguments],
            capture_output=True,
            check=True,
            text=True,
            timeout=300,
        )
    except FileNotFoundError as exc:
        raise RuntimeError(
            "BioCartoon CLI was not found. Install it separately (for example "
            "'uv tool install biocartoon') or specify --exe."
        ) from exc
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError(f"BioCartoon CLI timed out while running {arguments[0]}") from exc
    except subprocess.CalledProcessError as exc:
        detail = (exc.stderr or exc.stdout or "").strip()
        raise RuntimeError(
            f"BioCartoon {arguments[0]} failed (exit {exc.returncode}): {detail[:2000]}"
        ) from exc
    return result.stdout


def acquire_biocartoon_asset(
    catalog_id: str,
    *,
    out_dir: str | Path = "assets/biocartoon",
    manifest_path: str | Path = ".scifig/assets/biocartoon.json",
    executable: str | None = None,
    file_type: str = "auto",
    used_in: list[str] | None = None,
    force: bool = False,
) -> dict[str, Any]:
    """Fetch one reviewed ID through the upstream CLI, then register its provenance.

    Caller must select an icon after reviewing catalog search results and its
    individual license; this function never picks a result automatically.
    """
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._/-]*", catalog_id):
        raise ValueError("BioCartoon catalog ID contains unexpected characters")
    if file_type not in {"auto", "svg", "png"}:
        raise ValueError("file_type must be auto, svg, or png")
    # Reuse a previously downloaded file without invoking the external program
    # or network; a second figure only needs a provenance-manifest update.
    stem = re.sub(r"[^A-Za-z0-9._-]", "_", catalog_id).lstrip("._")
    if not stem:
        raise ValueError("BioCartoon ID does not yield a safe local filename")
    folder = Path(out_dir)
    metadata_file = folder / f"{stem}.json"
    svg_file = folder / f"{stem}.svg"
    png_file = folder / f"{stem}.png"
    if metadata_file.exists():
        try:
            stored = json.loads(metadata_file.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise ValueError(f"BioCartoon saved metadata is invalid: {metadata_file}") from exc
        if not isinstance(stored, dict) or stored.get("id") != catalog_id:
            raise ValueError("Existing BioCartoon metadata ID differs; refusing to overwrite another icon")
        if not force:
            selected_file = (
                svg_file if file_type == "svg" and svg_file.is_file()
                else png_file if file_type == "png" and png_file.is_file()
                else svg_file if file_type == "auto" and svg_file.is_file()
                else png_file if file_type == "auto" and png_file.is_file()
                else None
            )
            if selected_file is None:
                raise ValueError(
                    "BioCartoon metadata exists but the selected asset file does not; "
                    "use --force to repair or change format"
                )
            record = register_biocartoon_asset(
                manifest_path, metadata_path=metadata_file,
                local_file=selected_file, used_in=used_in or [],
            )
            return {
                "manifest": str(manifest_path),
                "metadata_file": str(metadata_file),
                "asset_file": str(selected_file),
                "asset": record,
                "reused": True,
            }
    elif not force and (svg_file.exists() or png_file.exists()):
        raise ValueError(
            "BioCartoon artwork exists without matching metadata; "
            "use --force to repair after reviewing the file"
        )

    exe = (
        executable
        or os.environ.get("SCIFIG_BIOCARTOON_BIN")
        or os.environ.get("MANIMBLE_BIOCARTOON")
        or "biocartoon"
    )
    if not shutil.which(exe):
        raise RuntimeError(
            "BioCartoon CLI is unavailable; install 'biocartoon' separately "
            "or set --exe / SCIFIG_BIOCARTOON_BIN."
        )

    try:
        metadata = json.loads(_run_biocartoon(exe, ["get", catalog_id, "--json"]))
    except json.JSONDecodeError as exc:
        raise RuntimeError("BioCartoon get did not return valid JSON") from exc
    if not isinstance(metadata, dict) or metadata.get("id") != catalog_id:
        raise RuntimeError("BioCartoon get returned a different or missing catalog ID")

    has_svg = bool(metadata.get("svg_url"))
    selected = ("svg" if has_svg else "png") if file_type == "auto" else file_type
    if selected == "svg" and not has_svg:
        raise ValueError(f"{catalog_id} does not publish an SVG; request PNG or auto")

    # Avoid using external catalog IDs as path components.
    asset_file = folder / f"{stem}.{selected}"

    folder.mkdir(parents=True, exist_ok=True)
    try:
        fetched = json.loads(_run_biocartoon(
            exe, ["fetch", catalog_id, f"--{selected}", "--out", str(asset_file), "--json"]
        ))
    except json.JSONDecodeError as exc:
        raise RuntimeError("BioCartoon fetch did not return valid JSON") from exc
    if not isinstance(fetched, dict) or fetched.get("format") != selected:
        raise RuntimeError("BioCartoon fetch returned an unexpected file format")
    if not asset_file.is_file():
        raise RuntimeError("BioCartoon fetch reported success without writing the asset")

    metadata_file.write_text(
        json.dumps(metadata, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    record = register_biocartoon_asset(
        manifest_path,
        metadata_path=metadata_file,
        local_file=asset_file,
        used_in=used_in or [],
    )
    return {
        "manifest": str(manifest_path),
        "metadata_file": str(metadata_file),
        "asset_file": str(asset_file),
        "asset": record,
        "reused": False,
    }
