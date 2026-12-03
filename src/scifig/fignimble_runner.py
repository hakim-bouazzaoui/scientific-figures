"""Isolated trusted-code Fignimble rendering and machine-readable QC.

Inspected API target: upstream 0.3.2. No imports of Fignimble during ordinary scifig use.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import shutil
import sys
import tempfile
from importlib import metadata
from pathlib import Path
from typing import Any

TYPOGRAPHY_RC_KEYS: frozenset[str] = frozenset(
    {
        "font.family",
        "font.sans-serif",
        "font.serif",
        "font.monospace",
        "font.size",
        "font.weight",
        "axes.titlesize",
        "axes.labelsize",
        "xtick.labelsize",
        "ytick.labelsize",
        "legend.fontsize",
        "legend.title_fontsize",
        "figure.titlesize",
        "figure.labelsize",
        "text.usetex",
        "pdf.fonttype",
        "ps.fonttype",
        "svg.fonttype",
        "axes.linewidth",
        "lines.linewidth",
        "patch.linewidth",
        "xtick.major.width",
        "ytick.major.width",
    }
)

DOMAIN_FORBIDDEN_RC_KEYS: frozenset[str] = frozenset(
    {
        # Canvas geometry & DPI
        "figure.figsize",
        "figure.dpi",
        "savefig.dpi",
        "savefig.bbox",
        # Palette / color cycle / colormap
        "axes.prop_cycle",
        "image.cmap",
        # Background / transparency / dark mode
        "figure.facecolor",
        "axes.facecolor",
        "savefig.facecolor",
        "savefig.edgecolor",
        "savefig.transparent",
        *TYPOGRAPHY_RC_KEYS,
    }
)


def _merge_style_rc(
    base_rc: dict[str, Any],
    *,
    domain_rc: dict[str, Any] | None = None,
    strip_typography: bool = False,
    transparent: bool = False,
    explicit_rc: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Merge rcParams honoring domain < base < typography-strip < transparent < explicit."""

    merged: dict[str, Any] = {}
    if domain_rc:
        merged.update(
            {
                key: value
                for key, value in domain_rc.items()
                if key not in DOMAIN_FORBIDDEN_RC_KEYS
            }
        )
    merged.update(base_rc)
    if strip_typography:
        merged = {k: v for k, v in merged.items() if k not in TYPOGRAPHY_RC_KEYS}
    if transparent:
        merged["savefig.transparent"] = True
        merged["figure.facecolor"] = "none"
        merged["axes.facecolor"] = "none"
    if explicit_rc:
        merged.update(explicit_rc)
    return merged


def geometry_from_info(info, panel_ids=None, alignment_groups=None):
    """Convert top-left mm to bottom-left pt; never infer axes of imported artwork."""
    scale = 72 / 25.4
    height = float(info["size"][1])
    boxes, outer, skipped = {}, {}, []
    panel_ids = panel_ids or {}
    for e in info["elements"]:
        if e.get("kind") not in {"panel", "image", "inset"}:
            continue
        oid = str(e["oid"])
        pid = str(panel_ids.get(oid, (e.get("props") or {}).get("name") or oid))
        if pid in outer:
            raise ValueError(f"Duplicate geometry panel ID: {pid}")
        x, y, w, h = map(float, e["box"])
        outer[pid] = [x * scale, (height-y-h) * scale, (x+w)*scale, (height-y)*scale]
        margins = e.get("aligned") or e.get("margins")
        if not margins or (e.get("props") or {}).get("rotation") or e.get("kind") == "image":
            skipped.append(pid)
            continue
        left, top, right, bottom = map(float, margins)
        boxes[pid] = [(x + left) * scale, (height - y - h + bottom) * scale, (x + w - right) * scale, (height - y - top) * scale]
    return {"schema_version": 1, "units": "pt", "plot_boxes_pt": boxes,
            "element_boxes_pt": outer, "alignment_groups": alignment_groups or [],
            "exemptions": [], "unmeasured_plot_areas": skipped,
            "geometry_basis": "upstream reported native plot margins or alignment targets; check rendered PDF separately"}


def _write(path, value):
    Path(path).write_text(json.dumps(value, indent=2, ensure_ascii=False)+"\n", encoding="utf-8")


def run(config):
    from fignimble import Labels, Style
    from fignimble.render import Renderer

    from .fignimble_journals import register_extensions
    from .style import resolve_domain_rc

    register_extensions()
    source, output = Path(config["source"]), Path(config["output"])
    project_dir = Path(config.get("project_dir") or source.parent).resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    domain_profile = config.get("domain_profile")
    domain_rc = resolve_domain_rc(domain_profile) if domain_profile is not None else {}
    journal = config.get("journal")
    profile = config.get("journal_profile") or {}
    palette_cfg = config.get("palette") or None
    transparent = bool(config.get("transparent", False))
    overrides: dict = {}
    if profile.get("status") == "verified":
        requirements = profile["requirements"]
        # Only upstream-shaped typography fields are applied, other requirements remain audit obligations.
        for key, target in (("font", "font"), ("font_size", "size"), ("min_font", "min_font"), ("linewidth", "linewidth")):
            if key in requirements:
                overrides[target] = requirements[key]
        if "labels" in requirements:
            overrides["labels"] = dict(requirements["labels"])
        if isinstance(requirements.get("dpi"), dict) and "photo" in requirements["dpi"]:
            overrides["min_dpi"] = requirements["dpi"]["photo"]
        # Override upstream DPI rules for this process only when the verified profile supplies them.
        if journal and isinstance(requirements.get("dpi"), dict) and set(requirements["dpi"]) == {"photo", "combination", "line"}:
            from fignimble.journals import JOURNALS
            JOURNALS[journal["key"]] = {**JOURNALS[journal["key"]], "dpi": requirements["dpi"]}
    explicit_overrides = dict(config.get("style_overrides") or {})
    explicit_rc = dict(explicit_overrides.pop("rc", {}) or {})
    if "font_size" in explicit_overrides and "size" not in explicit_overrides:
        explicit_overrides["size"] = explicit_overrides.pop("font_size")
    if "labels" in explicit_overrides and isinstance(overrides.get("labels"), dict):
        overrides["labels"] = {**overrides["labels"], **explicit_overrides.pop("labels")}
    overrides.update(explicit_overrides)
    if explicit_rc:
        overrides["rc"] = explicit_rc

    class AdaptedRenderer(Renderer):
        def run_figure(self, file):
            fig = super().run_figure(file)
            if (
                journal
                or overrides
                or profile.get("status") == "verified"
                or transparent
                or palette_cfg
                or domain_rc
            ):
                old = fig.style
                props = dict(old.props)
                # A journal derivative must not silently keep conflicting rc font/line defaults.
                # Panel-specific explicit artist settings remain untouched and require final audit.
                props["rc"] = _merge_style_rc(
                    dict(old.rc),
                    domain_rc=domain_rc,
                    strip_typography=bool(journal or profile.get("status") == "verified"),
                    transparent=transparent,
                    explicit_rc=explicit_rc,
                )
                lab = dict(fig.labels.props)
                if journal:
                    j = journal["preset"]
                    props.update(font=j["font"], size=j["font_size"], min_font=j["min_font"],
                                 journal=journal["key"], min_dpi=j["dpi"]["photo"])
                    lab.update(j["labels"])
                elif profile.get("status") == "verified":
                    # A custom journal must not inherit the previous venue key.
                    props["journal"] = None
                if palette_cfg and "palette" not in explicit_overrides and palette_cfg.get("semantic"):
                    props["palette"] = dict(palette_cfg["semantic"])
                if transparent:
                    fig.props["background"] = None
                lab.update(overrides.get("labels", {}))
                props.update({k: v for k, v in overrides.items() if k not in {"labels", "rc"}})
                props["labels"] = Labels(**lab)
                fig.style = Style(**props)
                fig.labels = fig.style.labels
                fig.props["journal"] = fig.style.journal
            return fig

    # Cold cache in temporary directory; no reliance on interactive pickle cache for release builds.
    # Clean up any newly-created project-local .fignimble cache dir (e.g. from upstream @cached).
    original_cwd = Path.cwd()
    cache_candidates = list(dict.fromkeys([project_dir / ".fignimble", source.parent.resolve() / ".fignimble"]))
    existed_before = {path: path.exists() for path in cache_candidates}
    try:
        return _render(
            config,
            source,
            output,
            journal,
            profile,
            overrides,
            AdaptedRenderer,
            project_dir,
            palette_cfg,
            transparent,
            domain_profile,
        )
    finally:
        os.chdir(original_cwd)
        for cache_dir, existed in existed_before.items():
            if not existed and cache_dir.exists():
                shutil.rmtree(cache_dir, ignore_errors=True)


def _render(
    config,
    source,
    output,
    journal,
    profile,
    overrides,
    renderer_class,
    project_dir,
    palette_cfg,
    transparent,
    domain_profile=None,
):
    with tempfile.TemporaryDirectory(prefix="scifig-fignimble-") as cache:
        renderer = renderer_class(str(project_dir), cache=cache)
        info = renderer.render(str(source), sprites=False, dark=config["dark"])
        scifig_meta = {
            "fignimble_version": metadata.version("fignimble"),
            "source_sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
            "domain_profile": domain_profile,
            "journal": journal,
            "journal_profile": profile,
            "style_overrides": overrides,
            "transparent": transparent,
            "visual_review": "required",
        }
        if palette_cfg:
            scifig_meta["palette_id"] = palette_cfg.get("palette_id")
            scifig_meta["palette_sha256"] = palette_cfg.get("palette_sha256")
            if palette_cfg.get("path"):
                scifig_meta["palette_path"] = palette_cfg["path"]
        info["scifig"] = scifig_meta
        if info.get("thumb") and Path(info["thumb"]).is_file():
            preview = Path(config["report"]).with_name("fignimble-preview.png")
            shutil.copyfile(info["thumb"], preview)
            info["thumb"] = str(preview)
        _write(config["report"], info)
        if info.get("error") or any(e.get("error") for e in info.get("elements", [])):
            raise RuntimeError("Fignimble figure/panel failed; see preflight report")
        warnings = info.get("warnings", [])
        if any(w["level"] == "error" or (config["strict"] and w["level"] == "warning") for w in warnings):
            raise RuntimeError("Fignimble preflight failed; see report")
        for dim, actual in zip(("width_in", "height_in"), info["size"]):
            if config.get(dim) is not None and not math.isclose(config[dim]*25.4, actual, abs_tol=0.1):
                raise ValueError(f"{dim} does not match native geometry; revise editable source, do not silently scale panels")
        _write(config["geometry"], geometry_from_info(info, config.get("panel_ids"), config.get("alignment_groups")))
        with tempfile.TemporaryDirectory(dir=output.parent, prefix=".scifig-export-") as tmp:
            staged = Path(tmp) / output.name
            result = renderer.export(str(source), str(staged), dpi=config["dpi"], dark=config["dark"],
                                     journal=journal["key"] if journal else None)
            info["scifig"]["export"] = {**result, "path": str(output), "published": False}
            _write(config["report"], info)
            if not result.get("ok") or any("failed:" in str(w) for w in result.get("warnings", [])):
                raise RuntimeError("Fignimble export failed; see report")
            if config["strict"] and result.get("warnings"):
                raise RuntimeError("Strict Fignimble export warnings; see report")
            if not staged.is_file() or staged.stat().st_size == 0:
                raise RuntimeError("Missing or empty Fignimble export")
            # Keep a full-figure review snapshot. For PDF use the actual staged export,
            # avoiding an independent render with potentially different random state.
            preview = Path(config["report"]).with_name("fignimble-snapshot.png")
            if staged.suffix.lower() == ".pdf":
                import pymupdf
                with pymupdf.open(staged) as doc:
                    doc[0].get_pixmap(dpi=200, alpha=False).save(preview)
                snapshot_result = {"path": str(preview), "basis": "actual staged PDF"}
            else:
                snapshot_result = renderer.export(
                    str(source), str(preview), dpi=200, dark=config["dark"], journal=journal["key"] if journal else None
                )
                if any("failed:" in str(w) for w in snapshot_result.get("warnings", [])):
                    raise RuntimeError("Fignimble preview contains a failed panel")
            info["scifig"]["snapshot"] = snapshot_result
            if staged.suffix.lower() == ".png":
                from .export import set_png_dpi

                set_png_dpi(staged, config["dpi"])
            staged.replace(output)
            info["scifig"]["export"]["published"] = True
            _write(config["report"], info)
    return info


def main():
    run(json.loads(Path(sys.argv[1]).read_text(encoding="utf-8")))


if __name__ == "__main__":
    main()
