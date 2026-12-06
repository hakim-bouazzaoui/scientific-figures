"""Python <-> R theme materialization, context bundling, and manifest provenance."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from ..resource_loader import resource_text
from ..tokens import StyleTokens, tokens_to_dict, write_style_tokens
from .runtime import detect_r_runtime


def materialize_r_theme(out_path: str | Path) -> Path:
    """Copy packaged ``r/scifig_theme.R`` verbatim to *out_path*."""

    target = Path(out_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(resource_text("r/scifig_theme.R"), encoding="utf-8")
    return target


def write_r_context(
    tokens: StyleTokens | Mapping[str, Any],
    out_dir: str | Path,
) -> dict[str, Any]:
    """Write ``style-tokens.json`` and ``scifig_theme.R`` into *out_dir* for R scripts."""

    target_dir = Path(out_dir)
    target_dir.mkdir(parents=True, exist_ok=True)

    tok_dict = tokens_to_dict(tokens)
    tokens_path = write_style_tokens(tok_dict, target_dir / "style-tokens.json")
    theme_path = materialize_r_theme(target_dir / "scifig_theme.R")
    font_family = str((tok_dict.get("typography") or {}).get("resolved_family") or "sans-serif")

    return {
        "out_dir": str(target_dir),
        "tokens_path": str(tokens_path),
        "theme_path": str(theme_path),
        "tokens_sha256": str(tok_dict["tokens_sha256"]),
        "font_family": font_family,
        "env": {
            "SCIFIG_TOKENS_PATH": str(tokens_path.resolve()),
            "SCIFIG_THEME_R": str(theme_path.resolve()),
            "SCIFIG_FONT_FAMILY": font_family,
        },
    }


def capture_r_environment(
    packages: Sequence[str] | None = None,
    *,
    project_root: str | Path = ".",
    rscript: str | Path | None = None,
    use_renv: bool = True,
    timeout: int = 15,
) -> dict[str, Any]:
    """Capture a deterministic SHA-256-hashed R environment snapshot for manifest provenance."""

    info = detect_r_runtime(
        project_root=project_root,
        rscript=rscript,
        use_renv=use_renv,
        timeout=timeout,
    )

    if packages is not None:
        req = [str(p) for p in packages]
        pkg_versions: dict[str, str | None] = {p: info.installed_packages.get(p) for p in req}
        missing = [p for p in req if p not in info.installed_packages]
    else:
        pkg_versions = {k: info.installed_packages[k] for k in sorted(info.installed_packages)}
        missing = []

    payload: dict[str, Any] = {
        "schema_version": 1,
        "available": info.available,
        "rscript_path": info.rscript_path,
        "r_version": info.r_version,
        "r_version_string": info.r_version_string,
        "platform": info.platform,
        "lib_paths": list(info.lib_paths),
        "renv_detected": info.renv_detected,
        "renv_active": info.renv_active,
        "renv_lock_sha256": info.renv_lock_sha256,
        "capabilities": dict(info.capabilities),
        "fonts": dict(info.fonts),
        "packages": pkg_versions,
        "missing_packages": missing,
        "error": info.error,
    }
    canonical = json.dumps(
        payload,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    ).encode("utf-8")
    payload["snapshot_sha256"] = hashlib.sha256(canonical).hexdigest()
    return payload
