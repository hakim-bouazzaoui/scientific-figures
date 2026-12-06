"""TDD tests for scifig.compose 2D orthographic icons, optical ink-box centering, asset registry bridge, and anchors."""

from __future__ import annotations

import json
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

from scifig.assets import register_bioicon
from scifig.compose.adapters import NfMetroPanelAdapter, RSvgLitePanelAdapter
from scifig.compose.anchors import (
    AnchorRect,
    metro_station,
    metro_station_placement,
    resolve_slot_manifest,
    slot_manifest,
    station_snap,
    text_edge,
)
from scifig.compose.icons import (
    BUILTIN_ICONS,
    VectorIconSpec,
    compute_icon_transform,
    get_icon_spec,
    list_builtin_icons,
    load_registered_asset_icon,
    render_icon,
)


EXPECTED_BUILTIN_ICONS = (
    "brain_cns",
    "ffpe_cassette_2d",
    "dna_tube",
    "acgh_slide",
    "sequencer",
    "who_report",
    "biologist_review",
    "neural_net",
    "flask_assay",
    "vector_plus",
    "chevron_right",
    "thin_arrow",
)


def test_all_twelve_builtin_2d_orthographic_icons_valid_and_clean():
    names = list_builtin_icons()
    for icon_id in EXPECTED_BUILTIN_ICONS:
        assert icon_id in BUILTIN_ICONS
        assert icon_id in names
        spec = get_icon_spec(icon_id)
        assert isinstance(spec, VectorIconSpec)
        assert spec.viewbox == (0.0, 0.0, 40.0, 40.0)
        x0, y0, x1, y1 = spec.ink_bbox
        assert 0.0 <= x0 < x1 <= 40.0
        assert 0.0 <= y0 < y1 <= 40.0
        assert spec.license_id == "MIT"

        rendered = render_icon(icon_id, cx=100.0, cy=50.0, size=18.0)
        # Must parse as valid XML inside an SVG wrapper
        wrapped = f'<svg xmlns="http://www.w3.org/2000/svg">{rendered}</svg>'
        root = ET.fromstring(wrapped)
        # Editorial discipline: zero gradients, zero filters, zero text-arrow tics
        tags = {el.tag.split("}", 1)[-1] for el in root.iter()}
        assert "linearGradient" not in tags
        assert "radialGradient" not in tags
        assert "filter" not in tags
        assert "->" not in rendered and "\u2014" not in rendered


def test_optical_ink_box_centering_exact_alignment():
    # Deliberately asymmetric icon whose ink sits in [10, 30] x [2, 12] inside a 40x40 viewbox
    asym = VectorIconSpec(
        icon_id="asym_test",
        viewbox=(0.0, 0.0, 40.0, 40.0),
        ink_bbox=(10.0, 2.0, 30.0, 12.0),  # ink_w = 20, ink_h = 10, ink_cx = 20, ink_cy = 7
        renderer=lambda stroke="#1E293B", accent="#0F4D92": '<rect x="10" y="2" width="20" height="10"/>',
        license_id="MIT",
        origin="test",
    )
    tr = compute_icon_transform(asym, cx=100.0, cy=50.0, size=20.0, fit="ink")
    # Largest ink dimension (20) scales 1:1 to target size 20 -> scale = 1.0
    assert tr["scale"] == pytest.approx(1.0)
    # Optical center (20, 7) maps to exactly (100, 50)
    assert tr["rendered_cx"] == pytest.approx(100.0)
    assert tr["rendered_cy"] == pytest.approx(50.0)
    assert tr["rendered_x0"] == pytest.approx(90.0)
    assert tr["rendered_x1"] == pytest.approx(110.0)
    assert tr["rendered_y0"] == pytest.approx(45.0)
    assert tr["rendered_y1"] == pytest.approx(55.0)

    svg_g = render_icon(asym, cx=100.0, cy=50.0, size=20.0)
    assert "translate(80.00,43.00)" in svg_g
    assert "scale(1.0000)" in svg_g


def test_load_registered_asset_icon_from_scifig_assets(tmp_path: Path):
    assets_dir = tmp_path / ".scifig" / "assets"
    svg_file = tmp_path / "neuron.svg"
    svg_file.write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">'
        '<defs><clipPath id="clip0"><rect x="4" y="4" width="56" height="56"/></clipPath></defs>'
        '<g clip-path="url(#clip0)"><circle cx="32" cy="32" r="20" fill="#0F4D92"/></g>'
        "</svg>",
        encoding="utf-8",
    )
    register_bioicon(
        assets_dir / "bioicons.json",
        icon_id="neuron-01",
        name="Neuron",
        author="Bioicons Contributor",
        license_id="CC-BY-4.0",
        source="https://bioicons.com/icons/neuron-01",
        local_file=svg_file,
    )

    spec = load_registered_asset_icon("neuron-01", assets_dir=assets_dir)
    assert spec.icon_id == "neuron-01"
    assert spec.license_id == "CC-BY-4.0"
    assert spec.viewbox == pytest.approx((0.0, 0.0, 64.0, 64.0))
    rendered = render_icon(spec, cx=50.0, cy=50.0, size=20.0)
    assert "clip0" in rendered and 'id="clip0"' not in rendered  # IDs namespaced
    ET.fromstring(f'<svg xmlns="http://www.w3.org/2000/svg">{rendered}</svg>')

    with pytest.raises(KeyError):
        load_registered_asset_icon("missing-icon", assets_dir=assets_dir)


def test_slot_manifest_anchor_resolution(tmp_path: Path):
    manifest_path = tmp_path / "anchors.json"
    manifest_path.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "units": "pt",
                "width_pt": 200.0,
                "height_pt": 100.0,
                "anchors": {
                    "root_box": {"x": 20.0, "y": 10.0, "width": 60.0, "height": 20.0},
                    "badge": {"cx": 150.0, "cy": 50.0, "size": 10.0},
                },
            }
        ),
        encoding="utf-8",
    )
    rect_native = resolve_slot_manifest(manifest_path, "root_box")
    assert rect_native == AnchorRect(20.0, 10.0, 60.0, 20.0)

    # Mapped into a 400x200 pt panel starting at (10, 20) -> 2x uniform scale
    rect_mapped = slot_manifest(manifest_path, "root_box", panel_rect=(10.0, 20.0, 400.0, 200.0))
    assert rect_mapped.x == pytest.approx(50.0)
    assert rect_mapped.y == pytest.approx(40.0)
    assert rect_mapped.width == pytest.approx(120.0)
    assert rect_mapped.height == pytest.approx(40.0)

    badge = resolve_slot_manifest(manifest_path, "badge")
    assert badge.cx == pytest.approx(150.0) and badge.cy == pytest.approx(50.0)


def test_station_snap_and_metro_station_four_sides(tmp_path: Path):
    metro_svg = tmp_path / "metro.svg"
    metro_svg.write_text(
        """<svg xmlns="http://www.w3.org/2000/svg" width="400" height="200" viewBox="0 0 400 200">
        <metadata id="diagram-manifest"><![CDATA[{"version":"1.0","width":400,"height":200,"nodes":[{"id":"purity","x":200.0,"y":100.0,"w":12.0,"h":12.0}]}]]></metadata>
        <rect x="194.0" y="94.0" width="12.0" height="12.0" fill="#B84A39" data-station-id="purity"/>
        </svg>""",
        encoding="utf-8",
    )
    panel = NfMetroPanelAdapter().prepare(metro_svg, panel_id="metro", prefix="m_")
    st = station_snap(panel, "purity")
    assert st.x == pytest.approx(194.0)
    assert st.y == pytest.approx(94.0)
    assert st.cx == pytest.approx(200.0)
    assert st.cy == pytest.approx(100.0)

    # Map into canvas panel rect (10, 50, 200, 100) -> 0.5x scale
    st_canvas = station_snap(panel, "purity", panel_rect=(10.0, 50.0, 200.0, 100.0))
    assert st_canvas.cx == pytest.approx(110.0)
    assert st_canvas.cy == pytest.approx(100.0)

    # All 4 placements must maintain exact gap clearance with zero overlap
    for side in ("above", "below", "left", "right"):
        pos = metro_station_placement(st, size=24.0, placement=side, gap=6.0)
        assert pos == metro_station(st, size=24.0, placement=side, gap=6.0)
        x0, y0 = pos["x"], pos["y"]
        x1, y1 = x0 + pos["size"], y0 + pos["size"]
        if side == "above":
            assert y1 == pytest.approx(st.y - 6.0)
            assert pos["cx"] == pytest.approx(st.cx)
        elif side == "below":
            assert y0 == pytest.approx(st.bottom + 6.0)
            assert pos["cx"] == pytest.approx(st.cx)
        elif side == "left":
            assert x1 == pytest.approx(st.x - 6.0)
            assert pos["cy"] == pytest.approx(st.cy)
        elif side == "right":
            assert x0 == pytest.approx(st.right + 6.0)
            assert pos["cy"] == pytest.approx(st.cy)

    with pytest.raises(ValueError):
        metro_station_placement(st, size=20.0, placement="diagonal")


def test_text_edge_uses_textlength_and_falls_back_to_ttf_metrics(tmp_path: Path):
    # 1. With svglite textLength
    svg_with_tl = tmp_path / "with_tl.svg"
    svg_with_tl.write_text(
        """<svg xmlns="http://www.w3.org/2000/svg" width="200pt" height="80pt" viewBox="0 0 200 80">
          <text x="30.0" y="40.0" style="font-size: 7.0px; font-family: 'Liberation Sans';" textLength="54.25px">FFPE CNS tumors</text>
        </svg>""",
        encoding="utf-8",
    )
    panel = RSvgLitePanelAdapter().prepare(svg_with_tl, panel_id="p1", prefix="p1_")
    pt_right = text_edge(panel, "FFPE CNS tumors", edge="right")
    assert pt_right.measured_by == "textLength"
    assert pt_right.x == pytest.approx(30.0 + 54.25, abs=0.05)

    # 2. Without textLength -> falls back to TTFMetrics (or deterministic advance width)
    svg_no_tl = tmp_path / "no_tl.svg"
    svg_no_tl.write_text(
        """<svg xmlns="http://www.w3.org/2000/svg" width="200pt" height="80pt" viewBox="0 0 200 80">
          <text x="100.0" y="40.0" text-anchor="middle" font-size="10" font-family="Liberation Sans">Prospective 2026</text>
        </svg>""",
        encoding="utf-8",
    )
    pt_left = text_edge(svg_no_tl, "Prospective 2026", edge="left")
    pt_r = text_edge(svg_no_tl, "Prospective 2026", edge="right")
    assert pt_left.measured_by in {"ttf_metrics", "heuristic"}
    assert pt_left.x < 100.0 < pt_r.x
    assert (pt_left.x + pt_r.x) / 2.0 == pytest.approx(100.0, abs=0.01)
