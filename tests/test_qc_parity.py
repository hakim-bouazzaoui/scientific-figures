"""TDD tests for cross-format parity auditing in scifig.qc.parity."""

from __future__ import annotations

from pathlib import Path

import pytest
from PIL import Image

from scifig.export import set_png_dpi, svg_to_embedded_pdf
from scifig.qc import audit_format_parity, audit_outputs, findings_summary


def _make_clean_bundle(tmp_path: Path, stem: str = "fig1", *, width_mm: float = 88.0, height_mm: float = 40.0, dpi: int = 300) -> tuple[Path, Path, Path]:
    import pymupdf

    svg_path = tmp_path / f"{stem}.svg"
    pdf_path = tmp_path / f"{stem}.pdf"
    png_path = tmp_path / f"{stem}.png"

    vb_w = width_mm * 10.0
    vb_h = height_mm * 10.0
    svg_path.write_text(
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width_mm}mm" height="{height_mm}mm" viewBox="0 0 {vb_w:.0f} {vb_h:.0f}">'
        f'<rect x="0" y="0" width="{vb_w:.0f}" height="{vb_h:.0f}" fill="#FFFFFF"/>'
        '<rect x="30" y="30" width="260" height="140" fill="#0F4D92"/>'
        '<text x="40" y="260" font-size="28" font-family="Arial" fill="#111827">Cohort survival n = 42</text>'
        '<text x="40" y="330" font-size="24" font-family="Arial" fill="#111827">Hazard ratio 0.61 p = 0.004</text>'
        "</svg>",
        encoding="utf-8",
    )
    svg_to_embedded_pdf(svg_path, pdf_path, units_per_mm=10.0)

    doc = pymupdf.open(pdf_path)
    pix = doc[0].get_pixmap(dpi=dpi, alpha=False)
    pix.save(png_path)
    doc.close()
    set_png_dpi(png_path, dpi)
    return svg_path, pdf_path, png_path


def test_clean_sibling_bundle_passes_parity_with_zero_findings(tmp_path: Path) -> None:
    svg_path, pdf_path, png_path = _make_clean_bundle(tmp_path, "clean_bundle")
    rep = audit_format_parity([svg_path, pdf_path, png_path])
    assert rep["kind"] == "format_parity"
    assert rep["findings"] == [], rep
    assert rep["text_recall"] == pytest.approx(1.0, abs=1e-6)
    assert rep["pixel_mae"] is not None and rep["pixel_mae"] < 1.0
    assert rep["diff_pixel_frac"] is not None and rep["diff_pixel_frac"] < 0.005


def test_parity_dimension_mismatch_svg_pdf_and_png(tmp_path: Path) -> None:
    import pymupdf

    # 96-DPI vs 72-DPI 25% scale mismatch between SVG (180x100mm) and PDF (135x75mm)
    svg = tmp_path / "dim.svg"
    svg.write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" width="180mm" height="100mm" viewBox="0 0 510 283">'
        '<text x="20" y="40" font-size="10">Sample text</text>'
        "</svg>",
        encoding="utf-8",
    )
    pdf = tmp_path / "dim.pdf"
    doc = pymupdf.open()
    page = doc.new_page(width=135.0 * 72.0 / 25.4, height=75.0 * 72.0 / 25.4)
    page.insert_text((20, 40), "Sample text", fontsize=10.0)
    doc.save(pdf)
    doc.close()

    rep = audit_format_parity([svg, pdf], dim_tol_mm=0.5)
    assert any(f["code"] == "parity_dimension_mismatch" for f in rep["findings"]), rep

    # PNG with wrong physical DPI causing physical mm mismatch vs PDF
    svg2, pdf2, png2 = _make_clean_bundle(tmp_path, "dpi_mismatch")
    set_png_dpi(png2, 150)  # halves DPI -> doubles physical mm
    rep2 = audit_format_parity([svg2, pdf2, png2], dim_tol_mm=0.5)
    assert any(f["code"] == "parity_dimension_mismatch" for f in rep2["findings"]), rep2


def test_parity_text_outlined_and_text_loss(tmp_path: Path) -> None:
    import pymupdf

    svg = tmp_path / "text_test.svg"
    svg.write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" width="88mm" height="40mm" viewBox="0 0 249.45 113.39">'
        '<text x="10" y="25" font-size="9">Alpha Beta Gamma Delta Epsilon Zeta Eta Theta</text>'
        "</svg>",
        encoding="utf-8",
    )

    # Case 1: Outlined PDF (0 extractable text) -> parity_text_outlined
    outlined_pdf = tmp_path / "outlined.pdf"
    doc = pymupdf.open()
    page = doc.new_page(width=88.0 * 72.0 / 25.4, height=40.0 * 72.0 / 25.4)
    page.draw_rect(pymupdf.Rect(10, 10, 100, 40), color=(0, 0, 0), fill=(0.1, 0.3, 0.6))
    doc.save(outlined_pdf)
    doc.close()

    rep_outlined = audit_format_parity([svg, outlined_pdf])
    assert any(f["code"] == "parity_text_outlined" for f in rep_outlined["findings"]), rep_outlined
    assert rep_outlined["text_recall"] == 0.0

    # Case 2: Partial text loss (4 of 8 tokens -> recall 0.50 < 0.90) -> parity_text_loss
    loss_pdf = tmp_path / "loss.pdf"
    doc2 = pymupdf.open()
    page2 = doc2.new_page(width=88.0 * 72.0 / 25.4, height=40.0 * 72.0 / 25.4)
    page2.insert_text((10, 25), "Alpha Beta Gamma Delta", fontsize=9.0)
    doc2.save(loss_pdf)
    doc2.close()

    rep_loss = audit_format_parity([svg, loss_pdf], min_text_recall=0.90)
    assert any(f["code"] == "parity_text_loss" for f in rep_loss["findings"]), rep_loss
    assert rep_loss["text_recall"] == pytest.approx(0.5, abs=0.01)


def test_parity_visual_divergence_and_transparent_png_clean(tmp_path: Path) -> None:
    svg_path, pdf_path, png_path = _make_clean_bundle(tmp_path, "vis")

    # Mutate PNG with a large red block covering >20% of image -> visual divergence
    img = Image.open(png_path).convert("RGB")
    w, h = img.size
    for x in range(w // 2, w - 10):
        for y in range(10, h - 10):
            img.putpixel((x, y), (220, 20, 20))
    diverged_png = tmp_path / "vis_bad.png"
    img.save(diverged_png)
    set_png_dpi(diverged_png, 300)

    rep_bad = audit_format_parity([pdf_path, diverged_png], max_pixel_mae=6.0, max_diff_pixel_frac=0.03)
    assert any(f["code"] == "parity_visual_divergence" for f in rep_bad["findings"]), rep_bad
    assert rep_bad["pixel_mae"] > 6.0

    # Transparent white-equivalent RGBA PNG should composite cleanly over white without false positive
    rgba = Image.open(png_path).convert("RGBA")
    px = rgba.load()
    for x in range(w):
        for y in range(h):
            r, g, b, _ = px[x, y]
            if r > 250 and g > 250 and b > 250:
                px[x, y] = (255, 255, 255, 0)
    trans_png = tmp_path / "vis_trans.png"
    rgba.save(trans_png)
    set_png_dpi(trans_png, 300)

    rep_trans = audit_format_parity([pdf_path, trans_png])
    assert [f for f in rep_trans["findings"] if f["code"] == "parity_visual_divergence"] == []


def test_audit_outputs_check_parity_opt_in_and_multi_stem_grouping(tmp_path: Path) -> None:
    # Bundle 1: clean (88x40mm)
    svg1, pdf1, png1 = _make_clean_bundle(tmp_path, "fig1", width_mm=88.0, height_mm=40.0)
    # Bundle 2: clean (120x60mm — different dimensions from fig1, must NOT compare fig1 vs fig2!)
    svg2, pdf2, png2 = _make_clean_bundle(tmp_path, "fig2", width_mm=120.0, height_mm=60.0)

    multi = audit_format_parity([svg1, pdf1, png1, svg2, pdf2, png2])
    assert multi["findings"] == [], multi

    # Break parity on fig2 PNG by changing its DPI
    set_png_dpi(png2, 150)

    out_off = audit_outputs([svg2, pdf2, png2], check_parity=False)
    assert "parity" not in out_off
    assert all(r.get("kind") != "format_parity" for r in out_off["reports"])

    out_on = audit_outputs([svg2, pdf2, png2], check_parity=True)
    assert "parity" in out_on
    assert any(f["code"] == "parity_dimension_mismatch" for f in out_on["parity"]["findings"])
    assert findings_summary(out_on["reports"])["warning"] >= 1


def test_parity_aspect_only_mismatch_tolerance_and_malformed_svg_safety(tmp_path: Path) -> None:
    import pymupdf

    # 1. PNG without DPI but distorted 1:1 aspect vs 88x40mm PDF -> parity_dimension_mismatch
    _, pdf_path, _ = _make_clean_bundle(tmp_path, "asp")
    sq_png = tmp_path / "asp_square.png"
    Image.new("RGB", (300, 300), "white").save(sq_png, format="PNG")
    rep_asp = audit_format_parity([pdf_path, sq_png])
    assert any(f["code"] == "parity_dimension_mismatch" for f in rep_asp["findings"]), rep_asp

    # 2. Small sub-tolerance difference (0.2mm <= 0.5mm) -> 0 dimension findings
    svg_tol = tmp_path / "tol.svg"
    svg_tol.write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" width="88.2mm" height="40.1mm" viewBox="0 0 250 113">'
        '<text x="10" y="25" font-size="9">Cohort A</text>'
        "</svg>",
        encoding="utf-8",
    )
    pdf_tol = tmp_path / "tol.pdf"
    doc = pymupdf.open()
    page = doc.new_page(width=88.0 * 72.0 / 25.4, height=40.0 * 72.0 / 25.4)
    page.insert_text((10, 25), "Cohort A", fontsize=9.0)
    doc.save(pdf_tol)
    doc.close()
    rep_tol = audit_format_parity([svg_tol, pdf_tol], dim_tol_mm=0.5)
    assert rep_tol["findings"] == [], rep_tol

    # 3. Malformed SVG does not crash audit_format_parity
    bad_svg = tmp_path / "bad.svg"
    bad_svg.write_text("<svg><unclosed>", encoding="utf-8")
    rep_bad = audit_format_parity([bad_svg, pdf_tol])
    assert rep_bad["kind"] == "format_parity"

