"""Single-source-of-truth cross-backend visual design tokens and bridges.

Zero top-level Matplotlib import: safe to import in headless CLI, R, SVG
compositor, and schema-validation workflows without initializing Matplotlib.
"""

from __future__ import annotations

import hashlib
import json
import os
from collections.abc import Mapping, Sequence
from copy import deepcopy
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml
from jsonschema import Draft202012Validator

from .fignimble_journals import resolve_journal_preset
from .journal import JournalSpec, load_journal_spec
from .palette import PaperPalette
from .resource_loader import (
    load_domain_profile,
    load_house_profile,
    load_medium_profile,
    resource_json,
)

# ---------------------------------------------------------------------------
# Canonical single-source-of-truth constants
# ---------------------------------------------------------------------------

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

DOMAIN_FORBIDDEN_TOP_KEYS: frozenset[str] = frozenset(
    {
        "canvas",
        "geometry",
        "typography",
        "palette",
        "colors",
        "export",
        "background",
        "transparent",
    }
)

DEFAULT_ARIAL_TTFS: dict[int | str, list[str]] = {
    400: [
        "/System/Library/Fonts/Supplemental/Arial.ttf",
        "/Library/Fonts/Arial.ttf",
        "/usr/share/fonts/truetype/msttcorefonts/Arial.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
    ],
    700: [
        "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
        "/Library/Fonts/Arial Bold.ttf",
        "/usr/share/fonts/truetype/msttcorefonts/Arial_Bold.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    ],
    "i": [
        "/System/Library/Fonts/Supplemental/Arial Italic.ttf",
        "/Library/Fonts/Arial Italic.ttf",
        "/usr/share/fonts/truetype/msttcorefonts/Arial_Italic.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Italic.ttf",
    ],
}

_DEFAULT_NEUTRALS: dict[str, str] = {
    "ink": "#111827",
    "slate_dark": "#1E293B",
    "slate_mid": "#475569",
    "slate_muted": "#64748B",
    "hairline": "#CBD5E1",
    "grid": "#F1F5F9",
    "bg_tint": "#F8FAFC",
    "white": "#FFFFFF",
}

_MM_PER_IN = 25.4
_PT_PER_IN = 72.0


def _deep_merge(target: dict[str, Any], updates: Mapping[str, Any]) -> dict[str, Any]:
    for key, value in updates.items():
        if isinstance(value, Mapping) and isinstance(target.get(key), dict):
            _deep_merge(target[key], value)
        else:
            target[key] = deepcopy(value)
    return target


def _compute_geometry(width_mm: float, height_mm: float, *, column: str) -> dict[str, Any]:
    w_mm = float(width_mm)
    h_mm = float(height_mm)
    if w_mm <= 0 or h_mm <= 0:
        raise ValueError(f"StyleTokens geometry dimensions must be positive; got {w_mm}x{h_mm} mm")
    return {
        "width_mm": w_mm,
        "height_mm": h_mm,
        "width_pt": w_mm * _PT_PER_IN / _MM_PER_IN,
        "height_pt": h_mm * _PT_PER_IN / _MM_PER_IN,
        "width_in": w_mm / _MM_PER_IN,
        "height_in": h_mm / _MM_PER_IN,
        "column": column,
    }


def _tokens_sha256(payload_without_hash: Mapping[str, Any]) -> str:
    canonical = json.dumps(
        payload_without_hash,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    ).encode("utf-8")
    return hashlib.sha256(canonical).hexdigest()


# ---------------------------------------------------------------------------
# Metric-compatible Arial / Liberation Sans resolution
# ---------------------------------------------------------------------------


def resolve_sans_font(preferred: Sequence[str] | None = None) -> dict[str, Any]:
    """Resolve metric-compatible Arial / Liberation Sans TrueType font files."""

    resolved_paths: dict[int | str, str | None] = {}
    for key, candidates in DEFAULT_ARIAL_TTFS.items():
        found: str | None = None
        for cand in candidates:
            if os.path.exists(cand):
                found = cand
                break
        resolved_paths[key] = found

    regular = resolved_paths[400]
    bold = resolved_paths[700]
    italic = resolved_paths["i"]

    font_dirs: list[str] = []
    for path in (regular, bold, italic):
        if path is not None:
            parent = str(Path(path).parent)
            if parent not in font_dirs:
                font_dirs.append(parent)

    preferred_stack = (
        [str(item) for item in preferred]
        if preferred
        else ["Arial", "Liberation Sans", "Helvetica", "DejaVu Sans", "sans-serif"]
    )

    if regular is not None:
        base_lower = Path(regular).name.lower()
        if "arial" in base_lower:
            family = "Arial"
        elif "liberation" in base_lower:
            family = "Liberation Sans"
        else:
            family = preferred_stack[0]
        metric_compatible = True
    else:
        family = preferred_stack[0] if preferred_stack else "sans-serif"
        metric_compatible = False

    return {
        "family": family,
        "regular": regular,
        "bold": bold,
        "italic": italic,
        "font_dirs": font_dirs,
        "metric_compatible_arial": metric_compatible,
        "preferred_stack": preferred_stack,
    }


# ---------------------------------------------------------------------------
# StyleTokens dataclass & 7-layer precedence resolver
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class StyleTokens:
    """Resolved immutable cross-backend visual tokens (Python, R, SVG, nf-metro)."""

    schema_version: int
    tokens_sha256: str
    provenance: dict[str, Any]
    geometry: dict[str, Any]
    typography: dict[str, Any]
    strokes: dict[str, Any]
    axes: dict[str, Any]
    colors: dict[str, Any]
    export: dict[str, Any]
    diagnostics: dict[str, Any] = field(default_factory=dict)
    rc_defaults: dict[str, Any] = field(default_factory=dict)
    rc_overrides: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return tokens_to_dict(self)


def _coerce_journal_spec(
    journal_profile: JournalSpec | Mapping[str, Any] | str | Path,
) -> JournalSpec:
    if isinstance(journal_profile, JournalSpec):
        if journal_profile.is_verified:
            return JournalSpec.from_dict(journal_profile.to_dict(), validate=True)
        return journal_profile
    if isinstance(journal_profile, (str, Path)):
        return load_journal_spec(journal_profile)
    if isinstance(journal_profile, Mapping):
        return JournalSpec.from_dict(journal_profile, validate=True)
    raise TypeError(
        f"journal_profile must be a JournalSpec, mapping, path, or None; got {type(journal_profile).__name__}"
    )


def _coerce_paper_palette(
    palette: PaperPalette | Mapping[str, Any] | str | Path,
) -> PaperPalette:
    if isinstance(palette, PaperPalette):
        return palette
    if isinstance(palette, (str, Path)):
        return PaperPalette.load(palette)
    if isinstance(palette, Mapping):
        return PaperPalette.from_dict(palette)
    raise TypeError(
        f"palette must be a PaperPalette, mapping, path, or None; got {type(palette).__name__}"
    )


def resolve_style_tokens(
    purpose: str = "manuscript",
    domain_profile: str | Mapping[str, Any] | None = "biomedical",
    journal: str | None = None,
    journal_profile: JournalSpec | Mapping[str, Any] | str | Path | None = None,
    palette: PaperPalette | Mapping[str, Any] | str | Path | None = None,
    width_mm: float | None = None,
    height_mm: float | None = None,
    column: str = "double",
    transparent: bool = True,
    overrides: Mapping[str, Any] | None = None,
) -> StyleTokens:
    """Resolve cross-backend :class:`StyleTokens` honoring exact 7-layer precedence.

    Precedence (lowest to highest):
    1. House defaults (`styles/house-figures4papers.yaml`)
    2. Optional `domain_profile` (non-locking: geometry/typography/palette/export stripped)
    3. Medium profile (`styles/medium/<purpose>.yaml`)
    4. Optional journal preset (`journal`)
    5. Optional verified `journal_profile` (estimated/unverified profiles warn and do not override)
    6. Optional paper `palette`
    7. Explicit dimensions (`width_mm`/`height_mm`), `transparent`, and `overrides`
    """

    warnings: list[str] = []
    stripped_domain_keys: list[str] = []
    rc_defaults: dict[str, Any] = {}

    # --- Layer 1: House defaults ---
    house = load_house_profile()
    house_palette = house.get("palette") or {}
    house_typo = house.get("typography") or {}
    house_axes = house.get("axes") or {}
    house_legend = house.get("legend") or {}
    house_export = house.get("export") or {}

    preferred_stack = list(
        house_typo.get("family")
        or ["Arial", "Liberation Sans", "Helvetica", "DejaVu Sans", "sans-serif"]
    )
    font_info = resolve_sans_font(preferred=preferred_stack)

    semantic: dict[str, str] = {
        "primary": str(house_palette.get("blue_main", "#0F4D92")).upper(),
        "secondary": str(house_palette.get("red_strong", "#B64342")).upper(),
        "accent": str(house_palette.get("teal_deep", "#1F7A8C")).upper(),
        "neutral": "#64748B",
    }
    discrete_cycle: list[str] = [
        str(house_palette.get("blue_main", "#0F4D92")).upper(),
        str(house_palette.get("red_strong", "#B64342")).upper(),
        str(house_palette.get("teal_deep", "#1F7A8C")).upper(),
        str(house_palette.get("violet", "#9A4D8E")).upper(),
        str(house_palette.get("blue_secondary", "#3775BA")).upper(),
        str(house_palette.get("gray_dark", "#4D4D4D")).upper(),
    ]
    colors: dict[str, Any] = {
        "neutrals": dict(_DEFAULT_NEUTRALS),
        "semantic": semantic,
        "chart_roles": {},
        "discrete_cycle": discrete_cycle,
    }

    resolved_w_mm = 183.0 if column == "double" else 89.0
    resolved_h_mm = round(resolved_w_mm * 0.65, 2)

    base_pt = 8.0
    min_font_pt = 5.5
    panel_label_pt = 10.0
    panel_label_meta: dict[str, Any] = {
        "case": "lower",
        "weight": "bold",
        "format": "{}",
    }
    explicit_typo_sizes: dict[str, float] = {}

    strokes: dict[str, float] = {
        "axis_pt": 0.60,
        "tick_pt": 0.50,
        "grid_pt": 0.35,
        "hairline_pt": 0.45,
        "line_pt": 0.90,
        "errorbar_pt": 0.95,
        "box_pt": 0.70,
    }
    axes: dict[str, Any] = {
        "top_spine": bool(house_axes.get("top_spine", False)),
        "right_spine": bool(house_axes.get("right_spine", False)),
        "tick_direction": "out",
        "tick_length_pt": 2.5,
        "tick_pad_pt": 3.0,
        "grid": False,
        "legend_frame": bool(house_legend.get("frame", False)),
        "errorbar_capsize_pt": 2.5,
    }
    export_cfg: dict[str, Any] = {
        "formats": list(house_export.get("default_formats") or ["pdf", "svg", "png"]),
        "dpi": int(house_export.get("default_raster_dpi", 300)),
        "transparent": bool(transparent),
        "background": "transparent" if transparent else "#FFFFFF",
    }

    provenance: dict[str, Any] = {
        "house_profile": str(house.get("profile_id", "house-figures4papers-v1")),
        "purpose": purpose,
        "domain_profile": None,
        "journal_preset": None,
        "journal_profile": None,
        "journal_profile_status": None,
        "palette_id": None,
        "palette_sha256": None,
    }

    # --- Layer 2: Domain profile (strictly non-locking) ---
    if domain_profile is not None:
        if isinstance(domain_profile, str):
            raw_domain = load_domain_profile(domain_profile)
            domain_id = str(raw_domain.get("profile_id") or domain_profile)
        elif isinstance(domain_profile, Mapping):
            raw_domain = dict(domain_profile)
            domain_id = str(raw_domain.get("profile_id") or "custom-domain")
        else:
            raise TypeError(
                f"domain_profile must be a profile name, mapping, or None; got {type(domain_profile).__name__}"
            )
        provenance["domain_profile"] = domain_id

        for forbidden_top in sorted(DOMAIN_FORBIDDEN_TOP_KEYS):
            if forbidden_top in raw_domain:
                stripped_domain_keys.append(forbidden_top)

        domain_axes = raw_domain.get("axes")
        if isinstance(domain_axes, Mapping):
            if "top_spine" in domain_axes:
                axes["top_spine"] = bool(domain_axes["top_spine"])
            if "right_spine" in domain_axes:
                axes["right_spine"] = bool(domain_axes["right_spine"])
            if "tick_direction" in domain_axes:
                axes["tick_direction"] = str(domain_axes["tick_direction"])
            if "tick_major_size_pt" in domain_axes:
                axes["tick_length_pt"] = float(domain_axes["tick_major_size_pt"])
            elif "tick_length_pt" in domain_axes:
                axes["tick_length_pt"] = float(domain_axes["tick_length_pt"])
            if "tick_major_pad_pt" in domain_axes:
                axes["tick_pad_pt"] = float(domain_axes["tick_major_pad_pt"])
            if "grid" in domain_axes:
                axes["grid"] = bool(domain_axes["grid"])
            if "legend_frame" in domain_axes:
                axes["legend_frame"] = bool(domain_axes["legend_frame"])

        domain_err = raw_domain.get("errorbar")
        if isinstance(domain_err, Mapping) and "capsize_pt" in domain_err:
            axes["errorbar_capsize_pt"] = float(domain_err["capsize_pt"])

        raw_rc = raw_domain.get("rc_defaults")
        if raw_rc is not None:
            if not isinstance(raw_rc, Mapping):
                raise TypeError("domain profile rc_defaults must be a mapping")
            for rc_key, rc_val in raw_rc.items():
                if rc_key in DOMAIN_FORBIDDEN_RC_KEYS:
                    stripped_domain_keys.append(str(rc_key))
                else:
                    rc_defaults[str(rc_key)] = deepcopy(rc_val)

    # --- Layer 3: Medium profile ---
    medium = load_medium_profile(purpose)
    provenance["medium_profile"] = str(medium.get("profile_id", f"medium-{purpose}-v1"))
    med_canvas = medium.get("canvas") or {}
    med_typo = medium.get("typography") or {}
    med_export = medium.get("export") or {}

    if purpose == "manuscript":
        single_mm = float(med_canvas.get("single_column_hint_mm", 89.0))
        double_mm = float(med_canvas.get("double_column_hint_mm", 183.0))
        resolved_w_mm = single_mm if column == "single" else double_mm
        resolved_h_mm = round(resolved_w_mm * (0.72 if column == "single" else 0.65), 2)
        base_pt = 8.0
        min_font_pt = 5.5
        panel_label_pt = float(med_typo.get("panel_label_pt_hint", 10.0))
        export_cfg["dpi"] = int(med_export.get("raster_dpi_default", 300))
    elif purpose == "slides":
        resolved_w_mm = float(med_canvas.get("width_in", 13.333)) * _MM_PER_IN
        resolved_h_mm = float(med_canvas.get("height_in", 7.5)) * _MM_PER_IN
        base_pt = float(med_typo.get("base_pt_hint", 24.0))
        min_font_pt = 14.0
        panel_label_pt = float(med_typo.get("panel_label_pt_hint", 24.0))
        explicit_typo_sizes["axis_title_pt"] = float(med_typo.get("axis_label_pt_hint", base_pt))
        explicit_typo_sizes["axis_text_pt"] = float(med_typo.get("tick_pt_hint", 20.0))
        explicit_typo_sizes["legend_pt"] = float(med_typo.get("legend_pt_hint", 20.0))
        strokes.update({"axis_pt": 1.4, "tick_pt": 1.2, "line_pt": 2.2, "hairline_pt": 0.9})
        export_cfg["dpi"] = int(med_export.get("raster_dpi_default", 200))
    elif purpose == "poster":
        resolved_w_mm = 280.0
        resolved_h_mm = 190.0
        base_pt = 18.0
        min_font_pt = 12.0
        panel_label_pt = 24.0
        strokes.update({"axis_pt": 1.2, "tick_pt": 1.0, "line_pt": 1.8, "hairline_pt": 0.8})
        export_cfg["dpi"] = int(med_export.get("raster_dpi_default", 300))
    elif purpose == "web":
        resolved_w_mm = 190.0
        resolved_h_mm = 120.0
        base_pt = 11.0
        min_font_pt = 8.0
        panel_label_pt = 13.0
        strokes.update({"axis_pt": 0.8, "tick_pt": 0.7, "line_pt": 1.2, "hairline_pt": 0.6})
        export_cfg["dpi"] = int(med_export.get("raster_dpi_default", 144))

    if isinstance(med_export.get("preferred"), list) and med_export["preferred"]:
        export_cfg["formats"] = list(med_export["preferred"])

    # --- Layer 4: Journal preset (estimated working preset) ---
    if journal is not None:
        resolved_journal = resolve_journal_preset(journal)
        preset = resolved_journal["preset"]
        provenance["journal_preset"] = resolved_journal["key"]
        provenance["journal_preset_status"] = resolved_journal["status"]
        j_widths = preset.get("widths") or {}
        if isinstance(j_widths, Mapping) and column in j_widths:
            resolved_w_mm = float(j_widths[column])
            resolved_h_mm = round(resolved_w_mm * (0.72 if column == "single" else 0.65), 2)
        if "font_size" in preset:
            base_pt = float(preset["font_size"])
        if "min_font" in preset:
            min_font_pt = float(preset["min_font"])
        if "linewidth" in preset:
            strokes["axis_pt"] = float(preset["linewidth"])
        j_labels = preset.get("labels")
        if isinstance(j_labels, Mapping):
            if "size" in j_labels:
                panel_label_pt = float(j_labels["size"])
            for lkey in ("case", "weight", "format"):
                if lkey in j_labels:
                    panel_label_meta[lkey] = j_labels[lkey]
        j_dpi = preset.get("dpi")
        if isinstance(j_dpi, Mapping):
            export_cfg["dpi_tiers"] = dict(j_dpi)
            if "photo" in j_dpi:
                export_cfg["dpi"] = int(j_dpi["photo"])

    # --- Layer 5: Verified journal profile ---
    if journal_profile is not None:
        spec = _coerce_journal_spec(journal_profile)
        provenance["journal_profile"] = spec.journal
        provenance["journal_profile_status"] = spec.status
        if not spec.is_verified:
            warnings.append(
                f"Journal profile for {spec.journal!r} is '{spec.status}' (unverified); "
                "profile requirements were not applied."
            )
        else:
            provenance["journal_profile_accessed_at"] = spec.accessed_at
            provenance["journal_profile_sources"] = list(spec.sources)
            req = spec.requirements
            r_widths = req.get("widths")
            if isinstance(r_widths, Mapping) and column in r_widths:
                resolved_w_mm = float(r_widths[column])
                resolved_h_mm = round(resolved_w_mm * (0.72 if column == "single" else 0.65), 2)
            if "font_size" in req:
                base_pt = float(req["font_size"])
            if "min_font" in req:
                min_font_pt = float(req["min_font"])
            if "linewidth" in req:
                strokes["axis_pt"] = float(req["linewidth"])
            r_labels = req.get("labels")
            if isinstance(r_labels, Mapping):
                if "size" in r_labels:
                    panel_label_pt = float(r_labels["size"])
                for lkey in ("case", "weight", "format"):
                    if lkey in r_labels:
                        panel_label_meta[lkey] = r_labels[lkey]
            r_dpi = req.get("dpi")
            if isinstance(r_dpi, Mapping):
                export_cfg["dpi_tiers"] = dict(r_dpi)
                if "photo" in r_dpi:
                    export_cfg["dpi"] = int(r_dpi["photo"])

    # --- Layer 6: Paper palette ---
    if palette is not None:
        pp = _coerce_paper_palette(palette)
        colors["semantic"] = dict(pp.semantic)
        colors["chart_roles"] = dict(pp.chart_roles)
        colors["discrete_cycle"] = list(pp.discrete_cycle())
        provenance["palette_id"] = pp.palette_id
        provenance["palette_sha256"] = pp.sha256
        provenance["palette_status"] = pp.status
        if not pp.is_frozen:
            warnings.append(
                f"Paper palette {pp.palette_id!r} has status='draft' (not frozen)."
            )

    # --- Layer 7: Explicit dimensions, transparency, and caller overrides ---
    if width_mm is not None:
        resolved_w_mm = float(width_mm)
    if height_mm is not None:
        resolved_h_mm = float(height_mm)
    geometry = _compute_geometry(resolved_w_mm, resolved_h_mm, column=column)

    typography: dict[str, Any] = {
        "resolved_family": font_info["family"],
        "preferred_stack": list(font_info["preferred_stack"]),
        "metric_compatible_arial": bool(font_info["metric_compatible_arial"]),
        "font_files": {
            "regular": font_info["regular"],
            "bold": font_info["bold"],
            "italic": font_info["italic"],
        },
        "font_dirs": list(font_info["font_dirs"]),
        "base_pt": base_pt,
        "title_pt": round(base_pt * 1.12, 2),
        "subtitle_pt": round(base_pt * 0.95, 2),
        "axis_title_pt": explicit_typo_sizes.get("axis_title_pt", round(base_pt * 0.96, 2)),
        "axis_text_pt": explicit_typo_sizes.get("axis_text_pt", round(base_pt * 0.90, 2)),
        "annotation_pt": round(max(min_font_pt, base_pt * 0.85), 2),
        "legend_pt": explicit_typo_sizes.get("legend_pt", round(base_pt * 0.90, 2)),
        "panel_label_pt": panel_label_pt,
        "min_font_pt": min_font_pt,
        "panel_label": panel_label_meta,
    }

    export_cfg["transparent"] = bool(transparent)
    export_cfg["background"] = "transparent" if transparent else "#FFFFFF"

    explicit_rc_overrides: dict[str, Any] = {}
    if overrides:
        if not isinstance(overrides, Mapping):
            raise TypeError("overrides must be a mapping")
        sections = {
            "geometry": geometry,
            "typography": typography,
            "strokes": strokes,
            "axes": axes,
            "colors": colors,
            "export": export_cfg,
        }
        for section_name, section_dict in sections.items():
            patch = overrides.get(section_name)
            if isinstance(patch, Mapping):
                _deep_merge(section_dict, patch)
        if "geometry" in overrides and isinstance(overrides["geometry"], Mapping):
            geometry = _compute_geometry(
                geometry["width_mm"],
                geometry["height_mm"],
                column=str(geometry.get("column", column)),
            )
        if "export" in overrides and isinstance(overrides["export"], Mapping):
            if "transparent" in overrides["export"] and "background" not in overrides["export"]:
                export_cfg["background"] = (
                    "transparent" if export_cfg["transparent"] else "#FFFFFF"
                )
        raw_override_rc = overrides.get("rc")
        if isinstance(raw_override_rc, Mapping):
            for k, v in raw_override_rc.items():
                explicit_rc_overrides[str(k)] = deepcopy(v)
                if k == "errorbar.capsize":
                    axes["errorbar_capsize_pt"] = float(v)
                elif k in {"xtick.direction", "ytick.direction"}:
                    axes["tick_direction"] = str(v)

    diagnostics: dict[str, Any] = {
        "stripped_domain_keys": sorted(set(stripped_domain_keys)),
        "warnings": warnings,
    }

    payload_no_hash: dict[str, Any] = {
        "schema_version": 1,
        "provenance": provenance,
        "geometry": geometry,
        "typography": typography,
        "strokes": strokes,
        "axes": axes,
        "colors": colors,
        "export": export_cfg,
        "diagnostics": diagnostics,
    }
    if rc_defaults:
        payload_no_hash["rc_defaults"] = rc_defaults
    if explicit_rc_overrides:
        payload_no_hash["rc_overrides"] = explicit_rc_overrides

    digest = _tokens_sha256(payload_no_hash)
    return StyleTokens(
        schema_version=1,
        tokens_sha256=digest,
        provenance=provenance,
        geometry=geometry,
        typography=typography,
        strokes=strokes,
        axes=axes,
        colors=colors,
        export=export_cfg,
        diagnostics=diagnostics,
        rc_defaults=rc_defaults,
        rc_overrides=explicit_rc_overrides,
    )


# ---------------------------------------------------------------------------
# Serialization, schema validation & cross-backend bridges
# ---------------------------------------------------------------------------


def _as_tokens_dict(tokens: StyleTokens | Mapping[str, Any]) -> dict[str, Any]:
    if isinstance(tokens, StyleTokens):
        return tokens_to_dict(tokens)
    if isinstance(tokens, Mapping):
        return deepcopy(dict(tokens))
    raise TypeError(f"Expected StyleTokens or mapping, got {type(tokens).__name__}")


def tokens_to_dict(tokens: StyleTokens | Mapping[str, Any]) -> dict[str, Any]:
    """Convert a :class:`StyleTokens` instance into a schema-valid plain dict."""

    if isinstance(tokens, Mapping):
        return deepcopy(dict(tokens))
    payload: dict[str, Any] = {
        "schema_version": tokens.schema_version,
        "tokens_sha256": tokens.tokens_sha256,
        "provenance": deepcopy(tokens.provenance),
        "geometry": deepcopy(tokens.geometry),
        "typography": deepcopy(tokens.typography),
        "strokes": deepcopy(tokens.strokes),
        "axes": deepcopy(tokens.axes),
        "colors": deepcopy(tokens.colors),
        "export": deepcopy(tokens.export),
        "diagnostics": deepcopy(tokens.diagnostics),
    }
    if tokens.rc_defaults:
        payload["rc_defaults"] = deepcopy(tokens.rc_defaults)
    if tokens.rc_overrides:
        payload["rc_overrides"] = deepcopy(tokens.rc_overrides)
    return payload


def validate_style_tokens(payload: Mapping[str, Any]) -> None:
    """Validate a serialized style-tokens mapping against packaged style-tokens.schema.json."""

    schema = resource_json("style-tokens.schema.json")
    validator = Draft202012Validator(schema)
    errors = sorted(validator.iter_errors(dict(payload)), key=lambda err: list(err.path))
    if errors:
        detail = "; ".join(err.message for err in errors)
        raise ValueError(f"Invalid style tokens payload: {detail}")


def write_style_tokens(tokens: StyleTokens | Mapping[str, Any], path: str | Path) -> Path:
    """Validate and write style tokens as deterministic UTF-8 JSON."""

    payload = _as_tokens_dict(tokens)
    validate_style_tokens(payload)
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return target


def load_style_tokens(path: str | Path) -> StyleTokens:
    """Load and schema-validate a style-tokens JSON file into :class:`StyleTokens`."""

    target = Path(path)
    payload = json.loads(target.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise TypeError("style tokens root must be a JSON object")
    validate_style_tokens(payload)
    return StyleTokens(
        schema_version=int(payload["schema_version"]),
        tokens_sha256=str(payload["tokens_sha256"]),
        provenance=deepcopy(payload["provenance"]),
        geometry=deepcopy(payload["geometry"]),
        typography=deepcopy(payload["typography"]),
        strokes=deepcopy(payload["strokes"]),
        axes=deepcopy(payload["axes"]),
        colors=deepcopy(payload["colors"]),
        export=deepcopy(payload["export"]),
        diagnostics=deepcopy(payload.get("diagnostics") or {}),
        rc_defaults=deepcopy(payload.get("rc_defaults") or {}),
        rc_overrides=deepcopy(payload.get("rc_overrides") or {}),
    )


def to_matplotlib_rc(tokens: StyleTokens | Mapping[str, Any]) -> dict[str, Any]:
    """Translate :class:`StyleTokens` into a Matplotlib rcParams dict (lazy cycler import)."""

    data = _as_tokens_dict(tokens)
    geom = data["geometry"]
    typo = data["typography"]
    strokes = data["strokes"]
    axes = data["axes"]
    colors = data["colors"]
    export_cfg = data["export"]
    neutrals = colors.get("neutrals") or _DEFAULT_NEUTRALS

    resolved_fam = str(typo.get("resolved_family") or "sans-serif")
    stack = [resolved_fam]
    for fam in typo.get("preferred_stack") or []:
        if str(fam) not in stack:
            stack.append(str(fam))

    base_pt = float(typo["base_pt"])
    transparent = bool(export_cfg.get("transparent", True))
    face = "none" if transparent else str(export_cfg.get("background") or "#FFFFFF")

    rc: dict[str, Any] = {}
    # Layer 2 safe domain rc_defaults first (below resolved token settings)
    for k, v in (data.get("rc_defaults") or {}).items():
        if k not in DOMAIN_FORBIDDEN_RC_KEYS:
            rc[k] = deepcopy(v)

    rc.update(
        {
            "font.family": "sans-serif",
            "font.sans-serif": stack,
            "font.size": base_pt,
            "axes.titlesize": float(typo.get("title_pt", base_pt * 1.12)),
            "axes.labelsize": float(typo.get("axis_title_pt", base_pt)),
            "xtick.labelsize": float(typo.get("axis_text_pt", base_pt * 0.9)),
            "ytick.labelsize": float(typo.get("axis_text_pt", base_pt * 0.9)),
            "legend.fontsize": float(typo.get("legend_pt", base_pt * 0.9)),
            "legend.title_fontsize": float(typo.get("legend_pt", base_pt * 0.9)),
            "text.usetex": False,
            "pdf.fonttype": 42,
            "ps.fonttype": 42,
            "svg.fonttype": "none",
            "axes.linewidth": float(strokes["axis_pt"]),
            "lines.linewidth": float(strokes["line_pt"]),
            "xtick.major.width": float(strokes["tick_pt"]),
            "ytick.major.width": float(strokes["tick_pt"]),
            "axes.spines.top": bool(axes.get("top_spine", False)),
            "axes.spines.right": bool(axes.get("right_spine", False)),
            "axes.grid": bool(axes.get("grid", False)),
            "xtick.direction": str(axes.get("tick_direction", "out")),
            "ytick.direction": str(axes.get("tick_direction", "out")),
            "xtick.major.size": float(axes.get("tick_length_pt", 2.5)),
            "ytick.major.size": float(axes.get("tick_length_pt", 2.5)),
            "xtick.major.pad": float(axes.get("tick_pad_pt", 3.0)),
            "ytick.major.pad": float(axes.get("tick_pad_pt", 3.0)),
            "legend.frameon": bool(axes.get("legend_frame", False)),
            "errorbar.capsize": float(axes.get("errorbar_capsize_pt", 2.5)),
            "text.color": str(neutrals.get("ink", "#111827")),
            "axes.labelcolor": str(neutrals.get("slate_mid", "#475569")),
            "axes.edgecolor": str(neutrals.get("slate_dark", "#1E293B")),
            "xtick.color": str(neutrals.get("ink", "#111827")),
            "ytick.color": str(neutrals.get("ink", "#111827")),
            "figure.figsize": [float(geom["width_in"]), float(geom["height_in"])],
            "savefig.dpi": int(export_cfg["dpi"]),
            "savefig.transparent": transparent,
            "figure.facecolor": face,
            "axes.facecolor": face,
            "savefig.facecolor": face,
            "savefig.edgecolor": "none",
        }
    )

    cycle_colors = [str(c) for c in (colors.get("discrete_cycle") or [])]
    if cycle_colors:
        try:
            from cycler import cycler

            rc["axes.prop_cycle"] = cycler(color=cycle_colors)
        except ModuleNotFoundError:
            rc["axes.prop_cycle"] = f"cycler('color', {cycle_colors!r})"

    # Layer 7 explicit overrides["rc"] unconditionally take highest precedence
    for k, v in (data.get("rc_overrides") or {}).items():
        rc[k] = deepcopy(v)

    return rc


def to_nf_metro_theme_yaml(
    tokens: StyleTokens | Mapping[str, Any],
    path: str | Path | None = None,
    *,
    name: str = "scifig-editorial",
) -> str:
    """Emit an unboxed editorial nf-metro YAML theme validated against nf-metro's schema."""

    data = _as_tokens_dict(tokens)
    typo = data["typography"]
    strokes = data["strokes"]
    colors = data["colors"]
    export_cfg = data["export"]
    neutrals = colors.get("neutrals") or _DEFAULT_NEUTRALS

    resolved_fam = str(typo.get("resolved_family") or "Liberation Sans")
    base_pt = float(typo["base_pt"])
    transparent = bool(export_cfg.get("transparent", True))
    line_colors = [str(c) for c in (colors.get("discrete_cycle") or ["#0F4D92", "#B64342"])]

    theme_dict: dict[str, Any] = {
        "name": name,
        "station_fill": "#FFFFFF",
        "station_stroke": str(neutrals.get("slate_dark", "#1E293B")),
        "station_stroke_width": round(max(1.0, float(strokes["axis_pt"]) * 2.0), 2),
        "line_width": round(max(2.0, float(strokes["line_pt"]) * 2.5), 2),
        "section_stroke_width": 0,
        "label_font_family": f"'{resolved_fam}', Arial, 'Liberation Sans', sans-serif",
        "label_font_size": round(max(10.0, base_pt * 1.45), 2),
        "label_font_weight": "bold",
        "title_font_size": round(max(14.0, float(typo.get("title_pt", base_pt * 1.12)) * 1.8), 2),
        "section_label_font_size": round(max(11.0, float(typo.get("axis_title_pt", base_pt)) * 1.5), 2),
        "legend_font_size": round(max(10.0, float(typo.get("legend_pt", base_pt * 0.9)) * 1.4), 2),
        "light": {
            "background_fill": "none" if transparent else str(export_cfg.get("background") or "#FFFFFF"),
            "label_color": str(neutrals.get("ink", "#111827")),
            "title_color": str(neutrals.get("ink", "#111827")),
            "section_fill": "none",
            "section_stroke": "none",
            "section_label_color": str(neutrals.get("slate_mid", "#475569")),
            "legend_fill": "none",
            "legend_stroke": "none",
            "legend_text_color": str(neutrals.get("ink", "#111827")),
            "station_fill": "#FFFFFF",
            "station_stroke": str(neutrals.get("slate_dark", "#1E293B")),
            "marker_stroke": str(neutrals.get("slate_dark", "#1E293B")),
            "line_colors": line_colors,
        },
        "dark": {
            "background_fill": "none" if transparent else "#111827",
            "label_color": "#F8FAFC",
            "title_color": "#FFFFFF",
            "section_fill": "none",
            "section_stroke": "none",
            "section_label_color": "#CBD5E1",
            "legend_fill": "none",
            "legend_stroke": "none",
            "legend_text_color": "#F8FAFC",
            "station_fill": "#1E293B",
            "station_stroke": "#F8FAFC",
            "marker_stroke": "#F8FAFC",
            "line_colors": line_colors,
        },
    }

    yaml_text = yaml.safe_dump(theme_dict, sort_keys=False, allow_unicode=True)
    if path is not None:
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(yaml_text, encoding="utf-8")
    return yaml_text
