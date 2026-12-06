"""TDD tests for scifig.compose SVG DOM normalization, panel adapters, canvas, spec, export, and CLI."""

from __future__ import annotations

import argparse
import json
import subprocess
import xml.etree.ElementTree as ET
from pathlib import Path
from types import SimpleNamespace

import pytest

from scifig.compose import (
    CompositeCanvas,
    MatplotlibPanelAdapter,
    NfMetroPanelAdapter,
    RSvgLitePanelAdapter,
    RawSvgPanelAdapter,
    build_canvas_from_spec,
    build_composite_from_spec,
    dispatch_compose,
    export_composite_project,
    export_svg_bundle,
    fix_svglite_polylines,
    inspect_panel_anchors,
    load_compose_spec,
    namespace_svg_ids,
    normalize_svg_fragment,
    parse_svg_length_pt,
    register_compose_subparser,
    resolve_css_light_dark,
    scope_css_selectors,
    strip_nf_metro_watermark,
    strip_svg_root_background,
    validate_compose_spec,
)
from scifig.export import read_png_dpi
from scifig.layout import audit_alignment_manifest


SAMPLE_SVGLITE = """<?xml version='1.0' encoding='UTF-8' ?>
<svg xmlns='http://www.w3.org/2000/svg' xmlns:xlink='http://www.w3.org/1999/xlink' class='svglite' width='200.00pt' height='100.00pt' viewBox='0.00 0.00 200.00 100.00'>
<defs>
  <style type='text/css'><![CDATA[
    .svglite line, .svglite polyline, .svglite rect {
      fill: none;
      stroke: #000000;
      stroke-linejoin: round;
    }
    .svglite text {
      white-space: pre;
    }
  ]]></style>
</defs>
<rect width='100%' height='100%' style='stroke: none; fill: #FFFFFF;' />
<defs>
  <clipPath id='c1'>
    <rect x='0.00' y='0.00' width='200.00' height='100.00' />
  </clipPath>
  <clipPath id='c10'>
    <rect x='10.00' y='10.00' width='180.00' height='80.00' />
  </clipPath>
  <marker id='arrow1' markerWidth='6' markerHeight='6' refX='3' refY='3'>
    <path d='M0,0 L6,3 L0,6 Z' fill='#1E293B'/>
  </marker>
</defs>
<g clip-path='url(#c1)'>
  <rect x='20.00' y='15.00' width='60.00' height='22.00' style='stroke-width: 0.75; stroke: #334155; fill: #F8FAFC;' />
  <polyline points='50.00,37.00 50.00,60.00 110.00,60.00' style='stroke-width: 0.60; stroke: #475569;' marker-end='url(#arrow1)' />
  <polyline points='10.00,10.00 20.00,20.00' style='fill: #0F4D92; stroke: none;' />
  <g clip-path='url(#c10)'>
    <text x='24.00' y='28.00' style='font-size: 7.00px; font-family: "Liberation Sans"; fill: #111827;' textLength='48.00px'>Cohort A</text>
  </g>
</g>
</svg>
"""


SAMPLE_NF_METRO = """<?xml version="1.0" encoding="UTF-8"?>
<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink"
     width="600" height="240" viewBox="0 0 600 240" style="color-scheme: light">
<defs>
  <linearGradient id="g1"><stop offset="0%" stop-color="#0F6E6E"/></linearGradient>
</defs>
<metadata id="diagram-manifest" data-schema-version="1.0"><![CDATA[{"version":"1.0","width":600,"height":240,"groups":[{"id":"main","color":"#0F6E6E","label":"Main"}],"nodes":[{"id":"align","label":"Read alignment","x":120.0,"y":120.0,"w":11.2,"h":18.5,"r":5.6,"rx":5.6,"region":"prep","groups":["main"]},{"id":"purity","label":"Manual purity","x":300.0,"y":80.0,"w":11.2,"h":11.2,"r":5.6,"rx":5.6,"region":"review","groups":["rerun"]}]}]]></metadata>
<style>.nf-metro-bg { fill: var(--nfm-map-bg, light-dark(#ffffff, #2b2b2b)); }
.nf-metro-station-label { fill: var(--nfm-map-label-color, light-dark(#111827, #e0e0e0)); }
.nf-metro-line-paint-main-stroke { stroke: light-dark(#0F6E6E, #128484); }</style>
<rect x="0" y="0" width="600" height="240" fill="#ffffff" class="nf-metro-bg" />
<path d="M120,120 L300,120" stroke="#0F6E6E" stroke-width="3.5" fill="none" />
<g class="nf-metro-station-group" data-node-id="align" data-node-cx="120.0" data-node-cy="120.0" data-node-w="11.2" data-node-h="18.5">
  <rect x="114.4" y="110.75" width="11.2" height="18.5" rx="5.6" fill="#ffffff" stroke="#111827" stroke-width="1.5" class="nf-metro-station" data-station-id="align" />
</g>
<g class="nf-metro-station-group" data-node-id="purity" data-node-cx="300.0" data-node-cy="80.0" data-node-w="11.2" data-node-h="11.2">
  <rect x="294.4" y="74.4" width="11.2" height="11.2" fill="#B84A39" stroke="#111827" stroke-width="1.5" class="nf-metro-station" data-station-id="purity" />
</g>
<text x="120.0" y="145.0" font-size="14" fill="#111827" font-family="Liberation Sans, Arial, sans-serif" text-anchor="middle" data-station-id="align">Read alignment</text>
<text x="300.0" y="102.0" font-size="14" fill="#111827" font-family="Liberation Sans, Arial, sans-serif" text-anchor="middle" data-station-id="purity">Manual purity</text>
<text x="592.0" y="232.0" font-size="8" fill="rgba(150, 150, 150, 0.6)" font-family="Liberation Sans" text-anchor="end">created with nf-metro v3.3.0</text>
</svg>
"""


def test_parse_svg_length_pt_conversions():
    assert parse_svg_length_pt("72pt") == pytest.approx(72.0)
    assert parse_svg_length_pt("96px") == pytest.approx(72.0)
    assert parse_svg_length_pt("96") == pytest.approx(72.0)
    assert parse_svg_length_pt("25.4mm") == pytest.approx(72.0)
    assert parse_svg_length_pt("2.54cm") == pytest.approx(72.0)
    assert parse_svg_length_pt("1in") == pytest.approx(72.0)
    assert parse_svg_length_pt("1pc") == pytest.approx(12.0)
    assert parse_svg_length_pt(None, default=10.0) == pytest.approx(10.0)
    with pytest.raises(ValueError):
        parse_svg_length_pt("100%")


def test_resolve_css_light_dark_handles_modes_and_nested_functions():
    css = (
        ".a { fill: light-dark(#ffffff, #2b2b2b); "
        "stroke: var(--x, light-dark(rgba(15, 77, 146, 0.9), rgb(100, 150, 220))); }"
    )
    light = resolve_css_light_dark(css, mode="light")
    assert "light-dark(" not in light
    assert "#ffffff" in light
    assert "rgba(15, 77, 146, 0.9)" in light
    assert "#2b2b2b" not in light

    dark = resolve_css_light_dark(css, mode="dark")
    assert "light-dark(" not in dark
    assert "#2b2b2b" in dark
    assert "rgb(100, 150, 220)" in dark
    assert "#ffffff" not in dark

    with pytest.raises(ValueError):
        resolve_css_light_dark(css, mode="sepia")


def test_scope_css_selectors_isolates_svglite_and_media():
    css = ".svglite line, .svglite polyline { fill: none; } @media screen { .label { fill: #111; } }"
    scoped = scope_css_selectors(css, "scifig_pa")
    assert ".scifig_pa .svglite line" in scoped
    assert ".scifig_pa .svglite polyline" in scoped
    assert ".scifig_pa .label" in scoped
    # Idempotent if applied again
    scoped_twice = scope_css_selectors(scoped, "scifig_pa")
    assert ".scifig_pa .scifig_pa" not in scoped_twice


def test_namespace_svg_ids_rewrites_all_references_without_substring_collision():
    svg = """<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" viewBox="0 0 100 100">
      <defs>
        <clipPath id="c1"><rect width="50" height="50"/></clipPath>
        <clipPath id="c10"><rect width="100" height="100"/></clipPath>
        <mask id="m1"><rect width="100" height="100" fill="white"/></mask>
        <filter id="f1"/>
        <marker id="mk1"><path d="M0,0 L4,2 L0,4 Z"/></marker>
        <path id="glyphA" d="M0,0 L10,10"/>
      </defs>
      <style>#c1 { opacity: 1; } .x { fill: url(#c10); }</style>
      <g clip-path="url(#c1)" mask="url(#m1)" filter="url(#f1)">
        <path d="M0,0 L20,20" marker-end="url(#mk1)" style="clip-path: url('#c10');" />
        <use href="#glyphA" xlink:href="#glyphA"/>
      </g>
    </svg>"""
    root = ET.fromstring(svg)
    id_map = namespace_svg_ids(root, "pa_")
    assert id_map["c1"] == "pa_c1"
    assert id_map["c10"] == "pa_c10"
    assert id_map["glyphA"] == "pa_glyphA"
    out = ET.tostring(root, encoding="unicode")
    assert 'id="pa_c1"' in out
    assert 'id="pa_c10"' in out
    assert 'clip-path="url(#pa_c1)"' in out
    assert 'mask="url(#pa_m1)"' in out
    assert 'filter="url(#pa_f1)"' in out
    assert 'marker-end="url(#pa_mk1)"' in out
    assert "url('#pa_c10')" in out or "url(#pa_c10)" in out
    assert 'href="#pa_glyphA"' in out
    assert "url(#c1)" not in out and "url(#c10)" not in out


def test_strip_background_fix_polylines_and_watermark():
    root = ET.fromstring(SAMPLE_SVGLITE)
    removed = strip_svg_root_background(root)
    assert removed == 1
    # Data rect must survive
    rects = [el for el in root.iter() if el.tag.endswith("rect")]
    assert any(r.attrib.get("width") == "60.00" for r in rects)

    fixed = fix_svglite_polylines(root, stroke_linejoin="miter")
    assert fixed == 1  # second polyline already has explicit fill: #0F4D92
    polylines = [el for el in root.iter() if el.tag.endswith("polyline")]
    assert "fill: none" in polylines[0].attrib.get("style", "") or polylines[0].attrib.get("fill") == "none"
    assert "#0F4D92" in polylines[1].attrib.get("style", "")

    metro_root = ET.fromstring(SAMPLE_NF_METRO)
    assert strip_nf_metro_watermark(metro_root) == 1
    assert "created with nf-metro" not in ET.tostring(metro_root, encoding="unicode").lower()


def test_r_svglite_and_nf_metro_and_matplotlib_adapters(tmp_path: Path):
    r_svg = tmp_path / "panel_a.svg"
    r_svg.write_text(SAMPLE_SVGLITE, encoding="utf-8")
    anchors_json = tmp_path / "anchors.json"
    anchors_json.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "units": "pt",
                "width_pt": 200.0,
                "height_pt": 100.0,
                "anchors": {"root_box": {"x": 20.0, "y": 15.0, "width": 60.0, "height": 22.0}},
            }
        ),
        encoding="utf-8",
    )

    pa = RSvgLitePanelAdapter().prepare(r_svg, panel_id="panel_a", prefix="ra_", anchors_path=anchors_json)
    assert pa.backend == "r-svglite"
    assert pa.viewbox == pytest.approx((0.0, 0.0, 200.0, 100.0))
    assert "ra_c1" in pa.inner_xml and "ra_c10" in pa.inner_xml
    assert f".{pa.scope_class} .svglite line" in pa.inner_xml
    assert 'class="svglite"' in pa.inner_xml
    assert "root_box" in pa.anchors

    m_svg = tmp_path / "panel_b.svg"
    m_svg.write_text(SAMPLE_NF_METRO, encoding="utf-8")
    pb = NfMetroPanelAdapter().prepare(m_svg, panel_id="panel_b", prefix="nfm_")
    assert pb.backend == "nf-metro"
    # Parsed BEFORE ID prefixing
    assert "purity" in pb.anchors and "align" in pb.anchors
    assert pb.anchors["purity"]["x"] == pytest.approx(294.4)
    assert pb.anchors["purity"]["width"] == pytest.approx(11.2)
    assert pb.metadata["diagram_manifest"]["version"] == "1.0"
    assert "created with nf-metro" not in pb.inner_xml.lower()
    assert "light-dark(" not in pb.inner_xml
    assert "nf-metro-bg" not in pb.inner_xml
    assert 'id="nfm_g1"' in pb.inner_xml

    mpl_svg = tmp_path / "panel_c.svg"
    mpl_svg.write_text(
        """<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" width="216pt" height="144pt" viewBox="0 0 216 144">
          <defs><path id="DejaVuSans-41" d="M0 0 L5 10 L10 0 Z"/></defs>
          <g id="figure_1"><g id="patch_1"><path d="M0 144 L216 144 L216 0 L0 0 z" style="fill: #ffffff"/></g>
          <use xlink:href="#DejaVuSans-41" x="20" y="30"/></g>
        </svg>""",
        encoding="utf-8",
    )
    pc = MatplotlibPanelAdapter().prepare(mpl_svg, panel_id="panel_c", prefix="mpl_")
    assert pc.backend == "matplotlib"
    assert 'id="mpl_DejaVuSans-41"' in pc.inner_xml
    assert '#mpl_DejaVuSans-41' in pc.inner_xml

    raw_p = RawSvgPanelAdapter().prepare(r_svg, panel_id="raw_p", prefix="raw_")
    assert raw_p.viewbox == pytest.approx((0.0, 0.0, 200.0, 100.0))


def test_composite_canvas_96_72_dpi_parity_modules_and_alignment_manifest(tmp_path: Path):
    r_svg = tmp_path / "a.svg"
    r_svg.write_text(SAMPLE_SVGLITE, encoding="utf-8")
    m_svg = tmp_path / "b.svg"
    m_svg.write_text(SAMPLE_NF_METRO, encoding="utf-8")

    # Test duck-typed StyleTokens object (zero hard dependency on scifig.tokens)
    fake_tokens = SimpleNamespace(
        to_dict=lambda: {
            "geometry": {"width_mm": 170.0},
            "typography": {"resolved_family": "Liberation Sans", "panel_label_pt": 11.0},
            "colors": {"neutrals": {"ink": "#111827", "slate_dark": "#1E293B"}, "semantic": {"primary": "#0F4D92"}},
        }
    )
    canvas = CompositeCanvas(width_mm=170.0, gap_mm=6.0, tokens=fake_tokens, figure_id="fig1")
    canvas.add_panel(r_svg, backend="r-svglite", panel_id="A", label="A", export_module=True)
    canvas.add_panel(m_svg, backend="nf-metro", panel_id="B", label="B", export_module=True)

    dims = canvas.canvas_dimensions()
    expected_w_pt = round(170.0 * 72.0 / 25.4, 2)
    expected_w_px = round(expected_w_pt * 96.0 / 72.0, 2)
    assert dims["width_pt"] == pytest.approx(expected_w_pt, abs=0.02)
    assert dims["width_px"] == pytest.approx(expected_w_px, abs=0.02)

    svg_str = canvas.to_svg()
    root = ET.fromstring(svg_str)
    vb = [float(v) for v in root.attrib["viewBox"].split()]
    w_px = float(root.attrib["width"])
    h_px = float(root.attrib["height"])
    # Exact W3C 96-DPI px vs 72-DPI pt ratio (4/3)
    assert w_px / vb[2] == pytest.approx(96.0 / 72.0, abs=1e-3)
    assert h_px / vb[3] == pytest.approx(96.0 / 72.0, abs=1e-3)

    # Standalone constitutive module export
    mod_svg, mod_w_mm, mod_h_mm = canvas.export_module_svg("A")
    mod_root = ET.fromstring(mod_svg)
    assert mod_w_mm == pytest.approx(170.0)
    assert mod_h_mm > 0
    assert float(mod_root.attrib["width"]) == pytest.approx(expected_w_px, abs=0.02)

    # Geometry manifest compatible with scifig.layout.audit_alignment_manifest
    manifest = canvas.geometry_manifest(
        alignment_groups=[{"id": "left_col", "panels": ["A", "B"], "edges": ["left", "right"]}]
    )
    assert audit_alignment_manifest(manifest, strict=True) == []


def test_compose_spec_validation_and_cli(tmp_path: Path, capsys):
    r_svg = tmp_path / "a.svg"
    r_svg.write_text(SAMPLE_SVGLITE, encoding="utf-8")
    m_svg = tmp_path / "b.svg"
    m_svg.write_text(SAMPLE_NF_METRO, encoding="utf-8")

    spec = {
        "schema_version": 1,
        "figure_id": "fig_test",
        "purpose": "manuscript",
        "layout": {"mode": "vertical_stack", "width_mm": 170.0, "gap_mm": 6.0, "margin_mm": [3.0, 3.0, 3.0, 3.0]},
        "panels": [
            {"id": "panel_a", "label": "A", "backend": "r-svglite", "svg": "a.svg", "export_module": True},
            {
                "id": "panel_b",
                "label": "B",
                "backend": "nf-metro",
                "svg": "b.svg",
                "export_module": True,
                "overlays": [
                    {
                        "icon": "biologist_review",
                        "anchor": {"type": "metro_station", "station_id": "purity", "placement": "above", "gap": 6.0},
                        "size": 42.0,
                        "accent": "#B84A39",
                    }
                ],
            },
        ],
        "export": {"formats": ["svg"], "dpi": 300, "export_modules": True},
    }
    validated = validate_compose_spec(spec)
    assert validated["figure_id"] == "fig_test"

    with pytest.raises(ValueError):
        validate_compose_spec({"schema_version": 1, "figure_id": "bad", "panels": []})

    spec_file = tmp_path / "compose.yaml"
    import yaml

    spec_file.write_text(yaml.safe_dump(spec), encoding="utf-8")
    loaded = load_compose_spec(spec_file)
    assert loaded["figure_id"] == "fig_test"

    # CLI subparser registration & execution (SVG-only so works with zero optional deps)
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command", required=True)
    register_compose_subparser(sub)

    out_dir = tmp_path / "built"
    args_build = parser.parse_args(["compose", "build", str(spec_file), "--out-dir", str(out_dir), "--format", "svg"])
    assert dispatch_compose(args_build) == 0
    payload = json.loads(capsys.readouterr().out)
    assert Path(payload["composite"]["svg"]).is_file()
    assert len(payload["modules"]) == 2

    args_inspect = parser.parse_args(["compose", "inspect-anchors", str(m_svg)])
    assert dispatch_compose(args_inspect) == 0
    inspected = json.loads(capsys.readouterr().out)
    assert inspected["backend"] == "nf-metro"
    assert "purity" in inspected["anchors"]

    # Direct Python API coverage for spec, anchor inspection, and SVG fragment normalization
    direct_canvas = build_canvas_from_spec(loaded, base_dir=tmp_path)
    assert len(direct_canvas.panels) == 2
    direct_res = build_composite_from_spec(spec_file, out_dir=tmp_path / "direct_out", formats=("svg",))
    assert Path(direct_res["composite"]["svg"]).is_file()
    direct_insp = inspect_panel_anchors(m_svg)
    assert "align" in direct_insp["anchors"]
    frag = normalize_svg_fragment(SAMPLE_SVGLITE, prefix="nf_", scope_class="scifig_nf", fix_polylines=True)
    assert "nf_c1" in frag["inner_xml"]
    assert frag["fixed_polyline_count"] == 1


def test_export_svg_bundle_fallback_chain_without_optional_libs(tmp_path: Path, monkeypatch):
    """Verify PDF fallback (rsvg-convert) and PNG set_png_dpi when cairosvg/resvg_py are absent."""
    import builtins
    import shutil

    real_import = builtins.__import__

    def _block_optional(name, *args, **kwargs):
        if name in {"cairosvg", "resvg_py"}:
            raise ImportError(f"blocked {name}")
        return real_import(name, *args, **kwargs)

    # Minimal 1x1 valid PNG bytes for mocked rsvg-convert PNG output
    import struct
    import zlib

    def _tiny_png_bytes() -> bytes:
        def chunk(tag: bytes, data: bytes) -> bytes:
            return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

        ihdr = struct.pack(">IIBBBBB", 4, 4, 8, 2, 0, 0, 0)
        raw = b"".join(b"\x00" + b"\xff\xff\xff" * 4 for _ in range(4))
        return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b"")

    def _fake_run(cmd, *args, **kwargs):
        out_idx = cmd.index("-o") + 1
        target = Path(cmd[out_idx])
        if "pdf" in cmd:
            target.write_bytes(b"%PDF-1.4\n%mock\n%%EOF\n")
        else:
            target.write_bytes(_tiny_png_bytes())
        return subprocess.CompletedProcess(cmd, 0, "", "")

    monkeypatch.setattr(builtins, "__import__", _block_optional)
    monkeypatch.setattr(shutil, "which", lambda name: "/usr/bin/rsvg-convert" if name == "rsvg-convert" else None)
    monkeypatch.setattr(subprocess, "run", _fake_run)

    svg = '<svg xmlns="http://www.w3.org/2000/svg" width="200" height="100" viewBox="0 0 150 75"><rect width="150" height="75" fill="#fff"/></svg>'
    res = export_svg_bundle(svg, tmp_path / "plate", width_mm=170.0, formats=("svg", "pdf", "png"), dpi=300)
    assert res["pdf_backend"] == "rsvg-convert"
    assert res["png_backend"] == "rsvg-convert"
    dx, dy = read_png_dpi(res["png"])
    assert dx == pytest.approx(300.0, abs=1.0)
    assert dy == pytest.approx(300.0, abs=1.0)


@pytest.mark.requires_r("ggplot2", "svglite", "ggalluvial")
@pytest.mark.requires_nf_metro
@pytest.mark.requires_svg_render
def test_live_two_panel_r_svglite_nf_metro_and_icons_zero_qc_findings(tmp_path: Path):
    """Live integration: real R svglite Panel A + real nf-metro Panel B + 2D icons -> SVG+PDF+300-DPI PNG with 0 QC findings."""
    # 1. Render a real R svglite Panel A (ggplot2 + ggalluvial via scifig_theme.R)
    theme_r = Path(__file__).resolve().parents[1] / "r" / "scifig_theme.R"
    panel_a_svg = tmp_path / "panel_a_raw.svg"
    r_script = tmp_path / "build_panel_a.R"
    r_script.write_text(
        f"""
source({json.dumps(str(theme_r))})
library(ggplot2)
library(ggalluvial)
df <- data.frame(
  stage1 = c("Screened", "Screened", "Screened"),
  stage2 = c("Included", "Included", "Excluded"),
  arm = c("Arm A", "Arm B", "Excluded"),
  n = c(48, 52, 20),
  stringsAsFactors = FALSE
)
stopifnot(sum(df$n) == 120)
p <- ggplot(df, aes(axis1 = stage1, axis2 = stage2, axis3 = arm, y = n)) +
  geom_alluvium(aes(fill = arm), width = 1/6, alpha = 0.75) +
  geom_stratum(width = 1/6, fill = "#F8FAFC", color = "#334155", linewidth = 0.35) +
  geom_text(stat = "stratum", aes(label = after_stat(stratum)), size = scifig_pt(7.0), family = scifig_font_family()) +
  scale_fill_manual(values = c("Arm A" = "#0F4D92", "Arm B" = "#1F7A8C", "Excluded" = "#94A3B8")) +
  theme_scifig_void() +
  theme(legend.position = "none")
scifig_save_svg(p, {json.dumps(str(panel_a_svg))}, width_mm = 160, height_mm = 62)
""",
        encoding="utf-8",
    )
    proc_r = subprocess.run(["Rscript", str(r_script)], capture_output=True, text=True, check=False)
    assert proc_r.returncode == 0, f"Rscript failed:\n{proc_r.stderr}"
    assert panel_a_svg.is_file()

    # 2. Render a real nf-metro Panel B
    mmd = tmp_path / "pipeline.mmd"
    mmd.write_text(
        """%%metro line: main | Analysis pipeline | #0F6E6E
%%metro line: qc | Quality control | #B57614
%%metro legend: bottom
%%metro marker: review | square, #B84A39
%%metro grid: prep | 0,0
%%metro grid: call | 1,0

graph LR
    subgraph prep [ ]
        %%metro exit: right | main, qc
        raw[FASTQ input]
        align[Read alignment]
        raw -->|main, qc| align
    end
    subgraph call [ ]
        %%metro entry: left | main, qc
        review[Manual review]
        report[Clinical report]
        review -->|main, qc| report
    end
    align -->|main| review
    align -->|qc| review
""",
        encoding="utf-8",
    )
    theme_yaml = tmp_path / "theme.yaml"
    theme_yaml.write_text(
        """name: scifig-editorial
station_glyph: dot
dot_ring: line
station_fill: "#ffffff"
station_stroke: "#111827"
label_font_family: "'Liberation Sans', Arial, Helvetica, sans-serif"
label_font_size: 13.0
section_stroke_width: 0
light:
  background_fill: "#ffffff"
  label_color: "#111827"
  section_fill: "none"
  section_stroke: "none"
  legend_fill: "none"
  legend_text_color: "#334155"
""",
        encoding="utf-8",
    )
    panel_b_svg = tmp_path / "panel_b_metro.svg"
    proc_m = subprocess.run(
        ["nf-metro", "render", str(mmd), "--theme", str(theme_yaml), "-o", str(panel_b_svg)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc_m.returncode == 0, f"nf-metro failed:\n{proc_m.stderr}"
    assert panel_b_svg.is_file()

    # 3. Compose Panel A + Panel B + 2D orthographic icons & export SVG + PDF + 300-DPI PNG + run QC
    canvas = CompositeCanvas(width_mm=170.0, gap_mm=8.0, figure_id="live_composite")
    canvas.add_panel(panel_a_svg, backend="r-svglite", panel_id="A", label="A", export_module=True)
    canvas.add_panel(panel_b_svg, backend="nf-metro", panel_id="B", label="B", export_module=True)
    canvas.add_icon("brain_cns", panel_id="A", cx=12.0, cy=12.0, size=14.0, accent="#0F4D92")
    canvas.add_metro_station_icon("B", "review", "biologist_review", placement="above", size=38.0, gap=6.0)

    result = export_composite_project(
        canvas,
        tmp_path / "out",
        formats=("svg", "pdf", "png"),
        dpi=300,
        export_modules=True,
        run_qc=True,
    )
    comp = result["composite"]
    assert Path(comp["svg"]).is_file()
    assert Path(comp["pdf"]).is_file() and Path(comp["pdf"]).stat().st_size > 1000
    assert Path(comp["png"]).is_file()
    dx, dy = read_png_dpi(comp["png"])
    assert dx == pytest.approx(300.0, abs=1.0)
    assert dy == pytest.approx(300.0, abs=1.0)

    # Zero QC findings on composite SVG, PNG, and PDF!
    assert comp["svg_audit"]["findings"] == [], comp["svg_audit"]["findings"]
    assert comp["png_audit"]["findings"] == [], comp["png_audit"]["findings"]
    assert comp["pdf_audit"]["findings"] == [], comp["pdf_audit"]["findings"]
    assert result["qc_findings_count"] == 0


@pytest.mark.requires_r("ggplot2", "svglite", "consort", "ggalluvial")
@pytest.mark.requires_nf_metro
@pytest.mark.requires_svg_render
def test_live_consort_svglite_and_nf_metro_composite(tmp_path: Path):
    """Live integration with native R `consort` svglite-open-first + nf-metro + 2D icons -> 0 QC findings."""
    theme_r = Path(__file__).resolve().parents[1] / "r" / "scifig_theme.R"
    consort_svg = tmp_path / "consort_raw.svg"
    r_script = tmp_path / "build_consort.R"
    r_script.write_text(
        f"""
source({json.dumps(str(theme_r))})
library(consort)
scifig_with_svg_device(
  {json.dumps(str(consort_svg))},
  width_mm = 155,
  height_mm = 75,
  stroke_linejoin = "miter",
  expr = {{
    scifig_set_consort_defaults(font_pt = 7.0)
    g <- add_box(txt = "Assessed for eligibility (n = 240)") |>
      add_side_box(txt = "Excluded (n = 21)") |>
      add_box(txt = "Analyzed cohort (n = 219)") |>
      add_split(txt = c("Retrospective (n = 76)", "Prospective (n = 143)"))
    grid::grid.newpage()
    grid::grid.draw(consort::build_grid(g))
  }}
)
""",
        encoding="utf-8",
    )
    proc_r = subprocess.run(["Rscript", str(r_script)], capture_output=True, text=True, check=False)
    assert proc_r.returncode == 0, f"consort Rscript failed:\n{proc_r.stderr}"
    assert consort_svg.is_file()

    mmd = tmp_path / "metro.mmd"
    mmd.write_text(
        """%%metro line: main | Core workflow | #0F6E6E
%%metro marker: gate | square, #B84A39
graph LR
    subgraph s1 [ ]
        a[Input]
        gate[QC gate]
        b[Report]
        a -->|main| gate
        gate -->|main| b
    end
""",
        encoding="utf-8",
    )
    metro_svg = tmp_path / "metro.svg"
    proc_m = subprocess.run(["nf-metro", "render", str(mmd), "-o", str(metro_svg)], capture_output=True, text=True, check=False)
    assert proc_m.returncode == 0, f"nf-metro failed:\n{proc_m.stderr}"

    canvas = CompositeCanvas(width_mm=170.0, gap_mm=8.0, figure_id="consort_metro")
    canvas.add_panel(consort_svg, backend="r-svglite", panel_id="A", label="A", export_module=True)
    canvas.add_panel(metro_svg, backend="nf-metro", panel_id="B", label="B", export_module=True)
    canvas.add_metro_station_icon("B", "gate", "biologist_review", placement="above", size=34.0, gap=6.0)
    result = export_composite_project(canvas, tmp_path / "out", formats=("svg", "pdf", "png"), dpi=300, run_qc=True)
    assert result["composite"]["svg_audit"]["findings"] == []
    assert result["composite"]["png_audit"]["findings"] == []
    assert result["composite"]["pdf_audit"]["findings"] == []
