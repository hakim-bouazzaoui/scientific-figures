from __future__ import annotations

import matplotlib
import pytest

matplotlib.use("Agg")

from scifig.style import FigureStyle, apply_publication_style
from scifig.template_plots import render_template


def test_house_style_keeps_editable_vector_text_and_true_type_pdf() -> None:
    apply_publication_style(FigureStyle())
    assert matplotlib.rcParams["svg.fonttype"] == "none"
    assert matplotlib.rcParams["pdf.fonttype"] == 42
    assert matplotlib.rcParams["ps.fonttype"] == 42
    assert matplotlib.rcParams["font.size"] == 16
    assert matplotlib.rcParams["axes.linewidth"] == 2.5


def test_ready_template_keeps_pdf_text_inside_fixed_canvas(tmp_path) -> None:
    fitz = pytest.importorskip("fitz")
    data = tmp_path / "roc.tsv"
    data.write_text(
        "y_true\tscore\n"
        "0\t0.05\n"
        "0\t0.20\n"
        "1\t0.80\n"
        "1\t0.95\n"
        "0\t0.40\n"
        "1\t0.70\n",
        encoding="utf-8",
    )
    output = tmp_path / "roc.pdf"
    render_template("roc", data, output)

    doc = fitz.open(output)
    page = doc[0]
    assert abs(page.rect.width - 5.2 * 72) < 0.1
    assert abs(page.rect.height - 4.6 * 72) < 0.1

    tolerance_pt = 1.0
    for word in page.get_text("words"):
        x0, y0, x1, y1 = map(float, word[:4])
        assert x0 >= -tolerance_pt
        assert y0 >= -tolerance_pt
        assert x1 <= page.rect.width + tolerance_pt
        assert y1 <= page.rect.height + tolerance_pt

    fonts = page.get_fonts(full=True)
    assert fonts
    assert all(str(font[2]) != "Type3" for font in fonts)
    doc.close()
