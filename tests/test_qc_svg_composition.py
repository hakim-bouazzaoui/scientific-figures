"""TDD tests for SVG composition bug detectors and additive metadata in scifig.qc.svg."""

from __future__ import annotations

from pathlib import Path

import pytest

from scifig.qc import audit_svg


def _write_raw(path: Path, xml: str) -> Path:
    path.write_text(xml, encoding="utf-8")
    return path


# ---------------------------------------------------------------------------
# 1. svg_unsupported_css (warning)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("name", "snippet"),
    [
        ("style_light_dark", '<style>.bg { fill: light-dark(#ffffff, #222222); }</style>'),
        ("style_var", '<style>.label { fill: var(--nfm-color, #111827); }</style>'),
        ("style_color_mix", '<style>.accent { fill: color-mix(in srgb, #0F4D92 70%, white); }</style>'),
        ("style_prefers_color_scheme", '<style>@media (prefers-color-scheme: dark) { .bg { fill: #111; } }</style>'),
        ("inline_var", '<rect x="10" y="10" width="40" height="20" style="fill: var(--panel-bg);"/>'),
        ("inline_light_dark", '<text x="10" y="30" style="fill: light-dark(#111, #eee);">Sample</text>'),
        ("inline_color_mix", '<rect x="10" y="10" width="40" height="20" style="stroke: color-mix(in srgb, red, blue);"/>'),
    ],
)
def test_svg_unsupported_css_detected(tmp_path: Path, name: str, snippet: str) -> None:
    svg = _write_raw(
        tmp_path / f"{name}.svg",
        f'<svg xmlns="http://www.w3.org/2000/svg" width="180mm" height="80mm" viewBox="0 0 510 226">{snippet}</svg>',
    )
    rep = audit_svg(svg)
    hits = [f for f in rep["findings"] if f["code"] == "svg_unsupported_css"]
    assert hits, f"Expected svg_unsupported_css for {name}, got {rep['findings']}"
    assert all(f["severity"] == "warning" for f in hits)


def test_svg_supported_css_clean(tmp_path: Path) -> None:
    svg = _write_raw(
        tmp_path / "clean_css.svg",
        '<svg xmlns="http://www.w3.org/2000/svg" width="180mm" height="80mm" viewBox="0 0 510 226">'
        '<style>.label { fill: #111827; font-family: "Liberation Sans", Arial, sans-serif; }</style>'
        '<rect x="10" y="10" width="40" height="20" style="fill: #EFF6FF; stroke: #0F4D92;"/>'
        '<text x="20" y="60" class="label" font-size="8">Clean label</text>'
        "</svg>",
    )
    assert audit_svg(svg)["findings"] == []


# ---------------------------------------------------------------------------
# 2. nested_svg_opaque_bg_rect (warning)
# ---------------------------------------------------------------------------


def test_nested_svg_opaque_bg_rect_detected_and_clean_exemptions(tmp_path: Path) -> None:
    # Defect 1: 100% width/height opaque white rect inside nested <svg>
    bad1 = _write_raw(
        tmp_path / "nested_pct.svg",
        '<svg xmlns="http://www.w3.org/2000/svg" width="180mm" height="80mm" viewBox="0 0 510 226">'
        '<svg x="10" y="10" width="240" height="200" viewBox="0 0 240 200">'
        '<rect width="100%" height="100%" style="stroke: none; fill: #FFFFFF;"/>'
        '<text x="20" y="30" font-size="8">Panel A</text>'
        "</svg></svg>",
    )
    rep1 = audit_svg(bad1)
    assert any(f["code"] == "nested_svg_opaque_bg_rect" and f["severity"] == "warning" for f in rep1["findings"])

    # Defect 2: explicit >=90% opaque rect inside nested <svg>
    bad2 = _write_raw(
        tmp_path / "nested_92pct.svg",
        '<svg xmlns="http://www.w3.org/2000/svg" width="180mm" height="80mm" viewBox="0 0 510 226">'
        '<svg x="10" y="10" width="200" height="100" viewBox="0 0 200 100">'
        '<rect x="2" y="2" width="194" height="96" fill="white"/>'
        "</svg></svg>",
    )
    rep2 = audit_svg(bad2)
    assert any(f["code"] == "nested_svg_opaque_bg_rect" and f["severity"] == "warning" for f in rep2["findings"])

    # Clean: root <svg> bg rect + nested transparent rect + nested <clipPath> rect + nested <90% data rect
    clean = _write_raw(
        tmp_path / "nested_clean.svg",
        '<svg xmlns="http://www.w3.org/2000/svg" width="180mm" height="80mm" viewBox="0 0 510 226">'
        '<rect width="100%" height="100%" fill="#FFFFFF"/>'
        '<svg x="10" y="10" width="200" height="100" viewBox="0 0 200 100">'
        '<defs><clipPath id="cp1"><rect x="0" y="0" width="200" height="100"/></clipPath></defs>'
        '<rect width="100%" height="100%" fill="none" stroke="#CBD5E1"/>'
        '<rect width="100%" height="100%" fill="#FFFFFF" fill-opacity="0"/>'
        '<rect x="20" y="20" width="100" height="50" fill="#EFF6FF"/>'
        "</svg></svg>",
    )
    assert [f for f in audit_svg(clean)["findings"] if f["code"] == "nested_svg_opaque_bg_rect"] == []


# ---------------------------------------------------------------------------
# 3. panel_letter_occluded (warning)
# ---------------------------------------------------------------------------


def test_panel_letter_occluded_by_nested_svg_or_opaque_rect(tmp_path: Path) -> None:
    # Defect 1: root panel letter painted BEFORE overlapping nested <svg>
    occ_svg = _write_raw(
        tmp_path / "occ_nested.svg",
        '<svg xmlns="http://www.w3.org/2000/svg" width="180mm" height="80mm" viewBox="0 0 510 226">'
        '<text x="12" y="20" font-size="11" font-weight="700">a</text>'
        '<svg x="0" y="0" width="240" height="200" viewBox="0 0 240 200">'
        '<line x1="10" y1="10" x2="100" y2="100" stroke="#111827"/>'
        "</svg></svg>",
    )
    rep_occ = audit_svg(occ_svg)
    assert any(f["code"] == "panel_letter_occluded" and f["severity"] == "warning" for f in rep_occ["findings"])

    # Defect 2: root panel letter painted BEFORE overlapping opaque <rect>
    occ_rect = _write_raw(
        tmp_path / "occ_rect.svg",
        '<svg xmlns="http://www.w3.org/2000/svg" width="180mm" height="80mm" viewBox="0 0 510 226">'
        '<text x="12" y="20" font-size="11" font-weight="700">B</text>'
        '<rect x="0" y="0" width="120" height="80" fill="#FFFFFF"/>'
        "</svg>",
    )
    rep_rect = audit_svg(occ_rect)
    assert any(f["code"] == "panel_letter_occluded" and f["severity"] == "warning" for f in rep_rect["findings"])

    # Clean: panel letter painted AFTER nested <svg>, or BEFORE non-overlapping nested <svg> / transparent rect
    clean = _write_raw(
        tmp_path / "not_occluded.svg",
        '<svg xmlns="http://www.w3.org/2000/svg" width="180mm" height="80mm" viewBox="0 0 510 226">'
        '<rect x="0" y="0" width="510" height="226" fill="#FFFFFF"/>'
        '<svg x="0" y="0" width="240" height="200" viewBox="0 0 240 200">'
        '<line x1="10" y1="10" x2="100" y2="100" stroke="#111827"/>'
        "</svg>"
        '<text x="12" y="20" font-size="11" font-weight="700">a</text>'
        '<text x="260" y="20" font-size="11" font-weight="700">b</text>'
        '<rect x="250" y="0" width="100" height="60" fill="none" stroke="#CBD5E1"/>'
        '<svg x="300" y="0" width="200" height="200" viewBox="0 0 200 200"/>'
        "</svg>",
    )
    assert [f for f in audit_svg(clean)["findings"] if f["code"] == "panel_letter_occluded"] == []


# ---------------------------------------------------------------------------
# 4. duplicate_svg_ids (error) & unscoped_svglite_css (warning)
# ---------------------------------------------------------------------------


def test_duplicate_svg_ids_error_and_clean_namespacing(tmp_path: Path) -> None:
    dup = _write_raw(
        tmp_path / "dup_ids.svg",
        '<svg xmlns="http://www.w3.org/2000/svg" width="180mm" height="80mm" viewBox="0 0 510 226">'
        '<defs><clipPath id="c1"><rect width="100" height="100"/></clipPath></defs>'
        '<svg x="250" y="0" width="240" height="200" viewBox="0 0 240 200">'
        '<defs><clipPath id="c1"><rect width="100" height="100"/></clipPath></defs>'
        "</svg></svg>",
    )
    rep = audit_svg(dup)
    hits = [f for f in rep["findings"] if f["code"] == "duplicate_svg_ids"]
    assert hits and all(f["severity"] == "error" for f in hits)
    assert "c1" in hits[0].get("duplicate_ids", [])

    clean = _write_raw(
        tmp_path / "unique_ids.svg",
        '<svg xmlns="http://www.w3.org/2000/svg" width="180mm" height="80mm" viewBox="0 0 510 226">'
        '<defs><clipPath id="pa_c1"><rect width="100" height="100"/></clipPath></defs>'
        '<svg x="250" y="0" width="240" height="200" viewBox="0 0 240 200">'
        '<defs><clipPath id="pb_c1"><rect width="100" height="100"/></clipPath></defs>'
        "</svg></svg>",
    )
    assert [f for f in audit_svg(clean)["findings"] if f["code"] == "duplicate_svg_ids"] == []


def test_unscoped_svglite_css_warning_and_clean_variants(tmp_path: Path) -> None:
    # Defect: .svglite CSS selector with no svglite-classed element/ancestor
    broken = _write_raw(
        tmp_path / "broken_svglite.svg",
        '<svg xmlns="http://www.w3.org/2000/svg" width="200pt" height="100pt" viewBox="0 0 200 100">'
        "<defs><style>.svglite line, .svglite polyline { fill: none; stroke: #000000; }</style></defs>"
        '<polyline points="10,10 50,50 90,10"/>'
        "</svg>",
    )
    rep_broken = audit_svg(broken)
    assert any(f["code"] == "unscoped_svglite_css" and f["severity"] == "warning" for f in rep_broken["findings"])

    # Clean 1: standalone svglite SVG with root class="svglite"
    standalone = _write_raw(
        tmp_path / "standalone_svglite.svg",
        '<svg xmlns="http://www.w3.org/2000/svg" class="svglite" width="200pt" height="100pt" viewBox="0 0 200 100">'
        "<defs><style>.svglite line, .svglite polyline { fill: none; stroke: #000000; }</style></defs>"
        '<polyline points="10,10 50,50 90,10"/>'
        "</svg>",
    )
    assert [f for f in audit_svg(standalone)["findings"] if f["code"] == "unscoped_svglite_css"] == []

    # Clean 2: composite SVG wrapping svglite content in <g class="svglite">
    composed = _write_raw(
        tmp_path / "composed_svglite.svg",
        '<svg xmlns="http://www.w3.org/2000/svg" width="180mm" height="80mm" viewBox="0 0 510 226">'
        '<g class="scifig_pa"><g class="svglite">'
        "<defs><style>.scifig_pa .svglite polyline { fill: none; }</style></defs>"
        '<polyline points="10,10 50,50 90,10"/>'
        "</g></g></svg>",
    )
    assert [f for f in audit_svg(composed)["findings"] if f["code"] == "unscoped_svglite_css"] == []


# ---------------------------------------------------------------------------
# 5. Additive metadata in audit_svg (width_mm, height_mm, font stats)
# ---------------------------------------------------------------------------


def test_audit_svg_additive_metadata_units_and_fonts(tmp_path: Path) -> None:
    # 180mm x 120mm via W3C 96-DPI px width/height with 72-DPI pt viewBox
    w_px = 180.0 * 96.0 / 25.4
    h_px = 120.0 * 96.0 / 25.4
    w_pt = 180.0 * 72.0 / 25.4
    h_pt = 120.0 * 72.0 / 25.4
    svg = _write_raw(
        tmp_path / "meta_px.svg",
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w_px:.3f}px" height="{h_px:.3f}px" viewBox="0 0 {w_pt:.3f} {h_pt:.3f}">'
        '<text x="10" y="20" font-size="10" font-family="Liberation Sans">Header</text>'
        '<text x="10" y="40" style="font-size: 6.5px; font-family: \'Arial\', sans-serif;">Footnote</text>'
        "</svg>",
    )
    rep = audit_svg(svg)
    assert rep["width_mm"] == pytest.approx(180.0, abs=0.05)
    assert rep["height_mm"] == pytest.approx(120.0, abs=0.05)
    assert rep["min_font_pt"] == pytest.approx(6.5, abs=0.05)
    assert rep["max_font_pt"] == pytest.approx(10.0, abs=0.05)
    assert "Liberation Sans" in rep["font_families"]
    assert "Arial" in rep["font_families"]

    # Explicit mm units with 10x viewBox scaling
    svg_mm = _write_raw(
        tmp_path / "meta_mm.svg",
        '<svg xmlns="http://www.w3.org/2000/svg" width="88mm" height="40mm" viewBox="0 0 880 400">'
        '<text x="20" y="60" font-size="28" font-family="Arial">Label</text>'
        "</svg>",
    )
    rep_mm = audit_svg(svg_mm)
    assert rep_mm["width_mm"] == pytest.approx(88.0, abs=0.05)
    assert rep_mm["height_mm"] == pytest.approx(40.0, abs=0.05)
    expected_pt = 28.0 * (88.0 * 72.0 / 25.4) / 880.0
    assert rep_mm["min_font_pt"] == pytest.approx(expected_pt, abs=0.1)
    assert rep_mm["max_font_pt"] == pytest.approx(expected_pt, abs=0.1)
    assert rep_mm["font_families"] == ["Arial"]


def test_sibling_svglite_isolation_and_nested_font_scaling(tmp_path: Path) -> None:
    # Panel A is valid svglite, Panel B drops class="svglite" -> must still flag unscoped_svglite_css
    mixed = _write_raw(
        tmp_path / "mixed_svglite.svg",
        '<svg xmlns="http://www.w3.org/2000/svg" width="180mm" height="80mm" viewBox="0 0 510 226">'
        '<g class="scifig_pa"><g class="svglite">'
        "<defs><style>.scifig_pa .svglite line { fill: none; }</style></defs>"
        '<line x1="0" y1="0" x2="100" y2="0"/>'
        "</g></g>"
        '<g id="panel_b">'
        "<defs><style>.svglite polyline { fill: none; }</style></defs>"
        '<polyline points="0,0 50,50 100,0"/>'
        "</g></svg>",
    )
    rep_mixed = audit_svg(mixed)
    assert any(f["code"] == "unscoped_svglite_css" and f["severity"] == "warning" for f in rep_mixed["findings"])

    # Nested SVG scaled by 0.5x: font-size="14" renders at 7.0 pt when root is 1pt/user-unit
    scaled = _write_raw(
        tmp_path / "nested_scale.svg",
        '<svg xmlns="http://www.w3.org/2000/svg" width="500pt" height="200pt" viewBox="0 0 500 200">'
        '<text x="10" y="20" font-size="10" font-family="Arial">Root</text>'
        '<svg x="0" y="0" width="250" height="100" viewBox="0 0 500 200">'
        '<text x="20" y="40" font-size="14" font-family="Liberation Sans">Nested</text>'
        "</svg></svg>",
    )
    rep_scaled = audit_svg(scaled)
    assert rep_scaled["min_font_pt"] == pytest.approx(7.0, abs=0.05)
    assert rep_scaled["max_font_pt"] == pytest.approx(10.0, abs=0.05)
    assert rep_scaled["font_families"] == ["Arial", "Liberation Sans"]

