from __future__ import annotations

import json
from pathlib import Path
from PIL import Image

from scifig.cli import main
from scifig.export import DEFAULT_ARIAL_TTFS, read_png_dpi, set_png_dpi, svg_to_embedded_pdf
from scifig.fontmetrics import TTFMetrics, load_ttf_metrics
from scifig.qc import (
    audit_against_journal_profile,
    audit_outputs,
    audit_pdf,
    audit_raster,
    audit_svg,
)


def _write_textured_png(path: Path, *, dpi: int | None = None) -> Path:
    img = Image.new("RGB", (400, 300), "white")
    for x in range(40, 200):
        for y in range(40, 140):
            img.putpixel((x, y), (15, 77, 146))
    img.save(path, format="PNG")
    if dpi is not None:
        set_png_dpi(path, dpi)
    return path


def _find_sample_ttf() -> Path:
    for candidates in DEFAULT_ARIAL_TTFS.values():
        for candidate in candidates:
            p = Path(candidate)
            if p.is_file():
                return p
    import matplotlib

    fallback = Path(matplotlib.get_data_path()) / "fonts" / "ttf" / "DejaVuSans.ttf"
    assert fallback.is_file(), "Expected at least one TrueType font for TTFMetrics test"
    return fallback


def test_png_phys_dpi_roundtrip_and_audit_min_dpi(tmp_path: Path) -> None:
    png = _write_textured_png(tmp_path / "panel.png")  # No 600-dpi pHYs chunk by default

    low_report = audit_raster(png, min_dpi=600)
    assert low_report["dpi"] == [0.0, 0.0]
    codes = {f["code"] for f in low_report["findings"]}
    assert "low_or_missing_dpi" in codes

    set_png_dpi(png, 600)
    dpi_x, dpi_y = read_png_dpi(png)
    assert abs(dpi_x - 600.0) < 0.5
    assert abs(dpi_y - 600.0) < 0.5

    ok_report = audit_raster(png, min_dpi=600)
    assert ok_report["dpi"] == [round(dpi_x, 1), round(dpi_y, 1)]
    assert {f["code"] for f in ok_report["findings"]} == set()


def test_audit_pdf_ignores_tight_vertical_leading_but_catches_real_overlap(tmp_path: Path) -> None:
    import pymupdf

    # Case 1: Clean stacked table row ('SNV' 8pt at y=20, 'Mutect2*' 6.5pt at y=28.8 -> 8.8pt leading)
    clean_pdf = tmp_path / "clean_rows.pdf"
    doc = pymupdf.open()
    page = doc.new_page(width=200, height=100)
    page.insert_text((20, 20), "SNV", fontsize=8.0)
    page.insert_text((20, 28.8), "Mutect2*", fontsize=6.5)
    doc.save(clean_pdf)
    doc.close()

    clean_res = audit_pdf(clean_pdf, require_embedded_fonts=False)
    assert [f for f in clean_res["findings"] if f["code"] == "text_collision"] == []
    assert abs(clean_res["width_mm"] - round(200 * 25.4 / 72.0, 2)) < 0.02
    assert abs(clean_res["height_mm"] - round(100 * 25.4 / 72.0, 2)) < 0.02
    assert abs(clean_res["min_font_pt"] - 6.5) < 0.1
    assert abs(clean_res["max_font_pt"] - 8.0) < 0.1

    # Case 2: Genuine collision on nearly same baseline (y=20 and y=23)
    bad_pdf = tmp_path / "bad_overlap.pdf"
    doc2 = pymupdf.open()
    page2 = doc2.new_page(width=200, height=100)
    page2.insert_text((20, 20), "SNV_Header", fontsize=8.0)
    page2.insert_text((22, 23), "Mutect2_Overlap", fontsize=8.0)
    doc2.save(bad_pdf)
    doc2.close()

    bad_res = audit_pdf(bad_pdf, require_embedded_fonts=False)
    assert any(f["code"] == "text_collision" for f in bad_res["findings"])


def test_svg_to_embedded_pdf_preserves_extractable_text(tmp_path: Path) -> None:
    svg = tmp_path / "sample.svg"
    svg.write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" width="88mm" height="40mm" viewBox="0 0 880 400">'
        '<rect x="10" y="10" width="860" height="380" fill="#FFFFFF" stroke="#0F4D92" stroke-width="2"/>'
        '<g transform="translate(40, 80)">'
        '<text x="0" y="0" font-size="28" font-weight="700" fill="#111827">a) Solid tumor NGS</text>'
        "</g>"
        "</svg>",
        encoding="utf-8",
    )
    out_pdf = tmp_path / "sample.pdf"
    svg_to_embedded_pdf(svg, out_pdf, units_per_mm=10.0)
    res = audit_pdf(out_pdf, require_embedded_fonts=False)
    assert res["extractable_text_chars"] >= len("a) Solid tumor NGS")
    assert abs(res["width_mm"] - 88.0) < 0.1
    assert abs(res["height_mm"] - 40.0) < 0.1
    assert not any(f["severity"] == "error" for f in res["findings"])


def test_audit_svg_clean_and_defects_and_dispatch(tmp_path: Path) -> None:
    clean_svg = tmp_path / "clean.svg"
    clean_svg.write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" width="88mm" height="40mm" viewBox="0 0 880 400">'
        '<text x="20" y="60" font-size="24"><tspan>Panel a)</tspan><tspan> Survival curve</tspan></text>'
        "</svg>",
        encoding="utf-8",
    )
    clean_res = audit_svg(clean_svg)
    assert clean_res["kind"] == "svg"
    assert clean_res["extractable_text_chars"] == len("Panel a) Survival curve")
    assert clean_res["findings"] == []

    # audit_outputs should classify .svg as supported, not unsupported
    dispatched = audit_outputs([clean_svg])
    assert dispatched["unsupported"] == []
    assert len(dispatched["reports"]) == 1
    assert dispatched["reports"][0]["kind"] == "svg"

    # Defective SVG: missing viewBox, em-dash & ASCII arrow, replacement glyph, external image href
    bad_svg = tmp_path / "defective.svg"
    bad_svg.write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" width="88mm" height="40mm">'
        '<image xlink:href="https://example.org/icon.png" width="20" height="20"/>'
        '<text x="10" y="20">Step 1 -> Step 2 \u2014 detail \ufffd</text>'
        "</svg>",
        encoding="utf-8",
    )
    bad_res = audit_svg(bad_svg)
    codes = {f["code"] for f in bad_res["findings"]}
    assert "missing_viewbox" in codes
    assert "llm_typography_tic" in codes
    assert "external_image_href" in codes
    assert "replacement_glyph" in codes
    assert any(
        f["code"] == "replacement_glyph" and f["severity"] == "error"
        for f in bad_res["findings"]
    )


def test_audit_against_journal_profile_checks_dpi_font_family_size_and_width() -> None:
    profile = {
        "schema_version": 1,
        "journal": "npj-precision-oncology",
        "status": "verified",
        "requirements": {
            "minimum_raster_dpi": 300,
            "min_font": 5.0,
            "allowed_font_families": ["Arial", "Helvetica"],
            "widths": {"single": 88, "double": 180},
        },
    }

    compliant_reports = [
        {
            "path": "fig1.png",
            "kind": "raster",
            "dpi": [600.0, 600.0],
            "findings": [],
        },
        {
            "path": "fig1.pdf",
            "kind": "pdf",
            "width_mm": 180.2,
            "height_mm": 110.0,
            "min_font_pt": 6.0,
            "max_font_pt": 9.0,
            "fonts": [
                {"xref": 1, "basefont": "ABCDEF+ArialMT", "embedded": True},
                {"xref": 2, "basefont": "BCDEFG+Arial-BoldMT", "embedded": True},
            ],
            "findings": [],
        },
    ]
    ok = audit_against_journal_profile(compliant_reports, profile)
    assert ok["journal"] == "npj-precision-oncology"
    assert ok["status"] == "verified"
    assert ok["findings"] == []

    noncompliant_reports = [
        {
            "path": "low.png",
            "kind": "raster",
            "dpi": [150.0, 150.0],
            "findings": [],
        },
        {
            "path": "bad.pdf",
            "kind": "pdf",
            "width_mm": 195.0,
            "height_mm": 110.0,
            "min_font_pt": 4.0,
            "max_font_pt": 8.0,
            "fonts": [
                {"xref": 3, "basefont": "XYZABC+Times-Roman", "embedded": True},
            ],
            "findings": [],
        },
    ]
    bad = audit_against_journal_profile(noncompliant_reports, profile)
    codes = {f["code"] for f in bad["findings"]}
    assert len(codes) == 4

    # Also support nested dpi.photo and min_font_pt keys
    alt_profile = {
        "journal": "custom-journal",
        "status": "estimated",
        "requirements": {
            "dpi": {"photo": 300, "combination": 600},
            "min_font_pt": 6.0,
        },
    }
    alt_res = audit_against_journal_profile(noncompliant_reports, alt_profile)
    assert alt_res["status"] == "estimated"
    assert len(alt_res["findings"]) == 2


def test_cli_audit_strict_blocks_on_warnings_and_supports_journal_profile(
    tmp_path: Path, capsys
) -> None:
    png = _write_textured_png(tmp_path / "low_dpi.png", dpi=150)
    profile_path = tmp_path / "profile.json"
    profile_path.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "journal": "npj-precision-oncology",
                "status": "verified",
                "requirements": {"minimum_raster_dpi": 300},
            }
        ),
        encoding="utf-8",
    )

    rc_non_strict = main(
        [
            "audit",
            str(png),
            "--min-dpi",
            "300",
            "--journal-profile",
            str(profile_path),
        ]
    )
    out_non_strict = json.loads(capsys.readouterr().out)
    assert rc_non_strict == 0
    assert out_non_strict["summary"]["warning"] >= 2
    assert out_non_strict["journal_compliance"]["journal"] == "npj-precision-oncology"
    assert len(out_non_strict["journal_compliance"]["findings"]) == 1

    rc_strict = main(
        [
            "audit",
            str(png),
            "--min-dpi",
            "300",
            "--journal-profile",
            str(profile_path),
            "--strict",
        ]
    )
    out_strict = json.loads(capsys.readouterr().out)
    assert rc_strict == 2
    assert out_strict["strict"] is True


def test_cli_export_svg_produces_embedded_pdf_and_600dpi_png(
    tmp_path: Path, capsys
) -> None:
    svg = tmp_path / "diagram.svg"
    svg.write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" width="88mm" height="40mm" viewBox="0 0 880 400">'
        '<rect x="0" y="0" width="880" height="400" fill="#FFFFFF"/>'
        '<rect x="20" y="20" width="840" height="360" fill="#EFF6FF" stroke="#0F4D92" stroke-width="4"/>'
        '<text x="50" y="120" font-size="28" font-weight="700" fill="#111827">a) Clinical workflow</text>'
        "</svg>",
        encoding="utf-8",
    )
    pdf_path = tmp_path / "out" / "diagram.pdf"
    png_path = tmp_path / "out" / "diagram.png"

    rc = main(
        [
            "export-svg",
            str(svg),
            "--pdf",
            str(pdf_path),
            "--png",
            str(png_path),
            "--dpi",
            "600",
            "--units-per-mm",
            "10.0",
        ]
    )
    payload = json.loads(capsys.readouterr().out)
    assert rc == 0
    assert payload == {"pdf": str(pdf_path), "png": str(png_path), "dpi": 600}
    assert pdf_path.is_file()
    assert png_path.is_file()

    dpi_x, dpi_y = read_png_dpi(png_path)
    assert abs(dpi_x - 600.0) < 0.5
    assert abs(dpi_y - 600.0) < 0.5

    raster_qc = audit_raster(png_path, min_dpi=600)
    assert raster_qc["findings"] == []

    pdf_qc = audit_pdf(pdf_path, require_embedded_fonts=True)
    assert pdf_qc["extractable_text_chars"] >= len("a) Clinical workflow")
    assert abs(pdf_qc["width_mm"] - 88.0) < 0.1
    assert not any(f["severity"] == "error" for f in pdf_qc["findings"])


def test_ttf_metrics_width_calculation() -> None:
    font_path = _find_sample_ttf()
    metrics = TTFMetrics(font_path)
    assert metrics.upem > 0
    w_wide = metrics.text_width("WWWW", 10.0)
    w_narrow = metrics.text_width("iiii", 10.0)
    w_double = metrics.text_width("WWWW", 20.0)
    assert w_wide > w_narrow > 0.0
    assert abs(w_double - 2.0 * w_wide) < 1e-6
    assert load_ttf_metrics(str(font_path)) is load_ttf_metrics(str(font_path))
