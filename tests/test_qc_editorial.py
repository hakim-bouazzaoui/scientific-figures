"""TDD tests for scifig.qc strangler-package split, text hygiene, and opt-in editorial QC."""

from __future__ import annotations

import ast
import html
import importlib
import subprocess
import sys
from pathlib import Path

import pytest

import scifig
import scifig.qc as qc_pkg
from scifig.export import DEFAULT_ARIAL_TTFS
from scifig.qc import (
    _finding,
    _inset_word_box,
    _rect_overlap,
    audit_accessibility_contract,
    audit_against_journal_profile,
    audit_color_set,
    audit_format_parity,
    audit_outputs,
    audit_pdf,
    audit_raster,
    audit_repro_lock,
    audit_statistics_contract,
    audit_svg,
    audit_svg_editorial,
    contrast_ratio,
    delta_e76,
    findings_summary,
    relative_luminance,
    repro_lock,
    sha256_file,
    write_audit_report,
)


def _find_unicode_ttf() -> str | None:
    for candidates in DEFAULT_ARIAL_TTFS.values():
        for candidate in candidates:
            if Path(candidate).is_file():
                return candidate
    import matplotlib

    fallback = Path(matplotlib.get_data_path()) / "fonts" / "ttf" / "DejaVuSans.ttf"
    return str(fallback) if fallback.is_file() else None


def _write_svg(path: Path, body: str, *, width: str = "180mm", height: str = "100mm", viewbox: str = "0 0 510 283") -> Path:
    path.write_text(
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="{viewbox}">\n'
        f"{body}\n"
        "</svg>\n",
        encoding="utf-8",
    )
    return path


def _write_pdf_lines(path: Path, items: list[tuple[float, float, str, float]], *, width: float = 510.0, height: float = 283.0) -> Path:
    import pymupdf

    doc = pymupdf.open()
    page = doc.new_page(width=width, height=height)
    ttf = _find_unicode_ttf()
    for x, y, text, fontsize in items:
        if ttf:
            page.insert_text((x, y), text, fontsize=fontsize, fontname="scifig_sans", fontfile=ttf)
        else:
            page.insert_text((x, y), text, fontsize=fontsize)
    doc.save(path)
    doc.close()
    return path


# ---------------------------------------------------------------------------
# 1. Strangler-package split, exact re-exports, and lazy dependency boundary
# ---------------------------------------------------------------------------


def test_qc_is_strangler_package_with_all_submodules_and_exact_reexports() -> None:
    src_qc_dir = Path(qc_pkg.__file__).resolve().parent
    assert Path(qc_pkg.__file__).name == "__init__.py"
    assert not (src_qc_dir.parent / "qc.py").exists(), "Legacy monolith src/scifig/qc.py must be deleted"

    expected_submodules = (
        "common",
        "raster",
        "pdf",
        "svg",
        "journal",
        "color",
        "contracts",
        "editorial",
        "parity",
        "dispatch",
    )
    loaded = {}
    for mod_name in expected_submodules:
        loaded[mod_name] = importlib.import_module(f"scifig.qc.{mod_name}")

    # Exact symbol identity across scifig -> scifig.qc -> submodule
    assert scifig.audit_pdf is qc_pkg.audit_pdf is audit_pdf is loaded["pdf"].audit_pdf
    assert scifig.audit_raster is qc_pkg.audit_raster is audit_raster is loaded["raster"].audit_raster
    assert scifig.audit_color_set is qc_pkg.audit_color_set is audit_color_set is loaded["color"].audit_color_set
    assert scifig.audit_outputs is qc_pkg.audit_outputs is audit_outputs is loaded["dispatch"].audit_outputs
    assert (
        scifig.audit_statistics_contract
        is qc_pkg.audit_statistics_contract
        is audit_statistics_contract
        is loaded["contracts"].audit_statistics_contract
    )
    assert qc_pkg.audit_svg is audit_svg is loaded["svg"].audit_svg
    assert qc_pkg.audit_svg_editorial is audit_svg_editorial is loaded["editorial"].audit_svg_editorial
    assert qc_pkg.audit_format_parity is audit_format_parity is loaded["parity"].audit_format_parity
    assert qc_pkg.audit_against_journal_profile is audit_against_journal_profile is loaded["journal"].audit_against_journal_profile
    assert qc_pkg.audit_accessibility_contract is audit_accessibility_contract is loaded["contracts"].audit_accessibility_contract
    assert qc_pkg.sha256_file is sha256_file is loaded["common"].sha256_file
    assert qc_pkg.repro_lock is repro_lock is loaded["common"].repro_lock
    assert qc_pkg.audit_repro_lock is audit_repro_lock is loaded["common"].audit_repro_lock
    assert qc_pkg._finding is _finding is loaded["common"]._finding
    assert qc_pkg.findings_summary is findings_summary is loaded["common"].findings_summary
    assert qc_pkg.write_audit_report is write_audit_report is loaded["common"].write_audit_report
    assert qc_pkg._rect_overlap is _rect_overlap is loaded["pdf"]._rect_overlap
    assert qc_pkg._inset_word_box is _inset_word_box is loaded["pdf"]._inset_word_box
    assert qc_pkg.relative_luminance is relative_luminance is loaded["color"].relative_luminance
    assert qc_pkg.contrast_ratio is contrast_ratio is loaded["color"].contrast_ratio
    assert qc_pkg.delta_e76 is delta_e76 is loaded["color"].delta_e76


def test_qc_lazy_imports_keep_pymupdf_pil_and_numpy_unloaded_for_svg(tmp_path: Path) -> None:
    # 1. Static AST check: zero top-level imports of pymupdf/fitz/PIL/numpy/rpy2 inside src/scifig/qc/*.py
    qc_dir = Path(qc_pkg.__file__).resolve().parent
    forbidden_top_level = {"pymupdf", "fitz", "PIL", "numpy", "scipy", "rpy2", "cairosvg", "resvg_py"}
    for py_file in sorted(qc_dir.glob("*.py")):
        tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
        for node in tree.body:
            if isinstance(node, ast.Import):
                for alias in node.names:
                    assert alias.name.split(".")[0] not in forbidden_top_level, (
                        f"Top-level optional import {alias.name!r} in {py_file.name}"
                    )
            elif isinstance(node, ast.ImportFrom) and node.module:
                assert node.module.split(".")[0] not in forbidden_top_level, (
                    f"Top-level optional from-import {node.module!r} in {py_file.name}"
                )

    # 2. Runtime check: audit_svg works without pymupdf/fitz ever being imported
    svg = _write_svg(tmp_path / "clean.svg", '<text x="20" y="30" font-size="8">Survival (n = 42)</text>')
    probe = (
        "import sys\n"
        "import scifig.qc as qc\n"
        f"rep = qc.audit_svg({str(svg)!r}, editorial=True)\n"
        "assert rep['findings'] == [], rep\n"
        "for mod in ('pymupdf', 'fitz'):\n"
        "    assert mod not in sys.modules, f'{mod} was eagerly imported'\n"
        "print('LAZY_QC_OK')\n"
    )
    proc = subprocess.run([sys.executable, "-c", probe], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr or proc.stdout
    assert "LAZY_QC_OK" in proc.stdout


# ---------------------------------------------------------------------------
# 2. Always-on expanded llm_typography_tic (SVG & PDF) + false-positive immunity
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("label", "expected_tic"),
    [
        ("Cohort A \u2014 summary", "\u2014"),
        ("DNA -> RNA", "->"),
        ("Mutation => Activation", "=>"),
        ("Feedback <- Signal", "<-"),
        ("Reversible <-> State", "<->"),
        ("Equivalence <=> Rule", "<=>"),
        ("Pipeline --> Output", "-->"),
        ("Input <-- Source", "<--"),
        ("Cohort A \u00b7 n = 42", " \u00b7 "),
        ("Arm A | Arm B", " | "),
        ("Stage 1 -- Stage 2", " -- "),
    ],
)
def test_always_on_llm_typography_tic_svg_and_pdf(tmp_path: Path, label: str, expected_tic: str) -> None:
    svg = _write_svg(tmp_path / "tic.svg", f'<text x="20" y="40" font-size="9">{html.escape(label)}</text>')
    svg_rep = audit_svg(svg)
    svg_tics = [f for f in svg_rep["findings"] if f["code"] == "llm_typography_tic"]
    assert svg_tics, f"Expected llm_typography_tic for SVG text {label!r}, got {svg_rep['findings']}"
    assert all(f["severity"] == "warning" for f in svg_tics)
    assert any(expected_tic in f.get("tics", []) for f in svg_tics)

    pdf = _write_pdf_lines(tmp_path / "tic.pdf", [(20, 40, label, 9.0)])
    pdf_rep = audit_pdf(pdf, require_embedded_fonts=False)
    pdf_tics = [f for f in pdf_rep["findings"] if f["code"] == "llm_typography_tic"]
    assert pdf_tics, f"Expected llm_typography_tic for PDF text {label!r}, got {pdf_rep['findings']}"
    assert all(f["severity"] == "warning" for f in pdf_tics)
    assert any(expected_tic in f.get("tics", []) for f in pdf_tics)


@pytest.mark.parametrize(
    "clean_label",
    [
        "scifig run --only_analysis",
        "--only_analysis",
        "|log2FC| > 1.5",
        "P(A|B) = 0.42",
        "Dose (mg\u00b7kg\u207b\u00b9)",
        "p <= 0.05",
        "Fold change (Treated - Control)",
    ],
)
def test_llm_typography_tic_false_positive_immunity_svg_and_pdf(tmp_path: Path, clean_label: str) -> None:
    svg = _write_svg(tmp_path / "clean.svg", f'<text x="20" y="40" font-size="9">{html.escape(clean_label)}</text>')
    svg_rep = audit_svg(svg)
    assert [f for f in svg_rep["findings"] if f["code"] == "llm_typography_tic"] == [], (
        f"False positive llm_typography_tic on SVG {clean_label!r}: {svg_rep['findings']}"
    )

    pdf = _write_pdf_lines(tmp_path / "clean.pdf", [(20, 40, clean_label, 9.0)])
    pdf_rep = audit_pdf(pdf, require_embedded_fonts=False)
    assert [f for f in pdf_rep["findings"] if f["code"] == "llm_typography_tic"] == [], (
        f"False positive llm_typography_tic on PDF {clean_label!r}: {pdf_rep['findings']}"
    )


# ---------------------------------------------------------------------------
# 3. Always-on placeholder_text (error) & tool_watermark (warning) in SVG & PDF
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "bad_label",
    [
        "Median OS: TBD",
        "Cutoff TBA",
        "TODO: add cohort size",
        "FIXME axis units",
        "Placeholder title",
        "Lorem ipsum dolor sit amet",
        "[insert p-value here]",
        "[TODO: confirm n]",
        "[tbd cohort]",
    ],
)
def test_always_on_placeholder_text_error_svg_and_pdf(tmp_path: Path, bad_label: str) -> None:
    svg = _write_svg(tmp_path / "placeholder.svg", f'<text x="20" y="40" font-size="9">{bad_label}</text>')
    svg_rep = audit_svg(svg)
    hits = [f for f in svg_rep["findings"] if f["code"] == "placeholder_text"]
    assert hits, f"Expected placeholder_text in SVG for {bad_label!r}"
    assert all(f["severity"] == "error" for f in hits)

    pdf = _write_pdf_lines(tmp_path / "placeholder.pdf", [(20, 40, bad_label, 9.0)])
    pdf_rep = audit_pdf(pdf, require_embedded_fonts=False)
    pdf_hits = [f for f in pdf_rep["findings"] if f["code"] == "placeholder_text"]
    assert pdf_hits, f"Expected placeholder_text in PDF for {bad_label!r}"
    assert all(f["severity"] == "error" for f in pdf_hits)


@pytest.mark.parametrize("clean_label", ["chrX", "XX", "XY", "chrX (XX vs XY)", "TBDC1 expression", "Inserted exon"])
def test_placeholder_text_false_positive_immunity_svg_and_pdf(tmp_path: Path, clean_label: str) -> None:
    svg = _write_svg(tmp_path / "clean_chr.svg", f'<text x="20" y="40" font-size="9">{clean_label}</text>')
    assert [f for f in audit_svg(svg)["findings"] if f["code"] == "placeholder_text"] == []

    pdf = _write_pdf_lines(tmp_path / "clean_chr.pdf", [(20, 40, clean_label, 9.0)])
    assert [f for f in audit_pdf(pdf, require_embedded_fonts=False)["findings"] if f["code"] == "placeholder_text"] == []


@pytest.mark.parametrize("watermark", ["created with nf-metro v3.3.0", "Made with BioRender", "Made with BioRender.com"])
def test_always_on_tool_watermark_svg_and_pdf(tmp_path: Path, watermark: str) -> None:
    svg = _write_svg(tmp_path / "wm.svg", f'<text x="20" y="270" font-size="7">{watermark}</text>')
    svg_hits = [f for f in audit_svg(svg)["findings"] if f["code"] == "tool_watermark"]
    assert svg_hits and all(f["severity"] == "warning" for f in svg_hits)

    pdf = _write_pdf_lines(tmp_path / "wm.pdf", [(20, 270, watermark, 7.0)])
    pdf_hits = [f for f in audit_pdf(pdf, require_embedded_fonts=False)["findings"] if f["code"] == "tool_watermark"]
    assert pdf_hits and all(f["severity"] == "warning" for f in pdf_hits)


def test_tool_watermark_clean_attribution_not_flagged(tmp_path: Path) -> None:
    svg = _write_svg(tmp_path / "ok.svg", '<text x="20" y="40" font-size="8">Bioinformatics metro pipeline</text>')
    assert [f for f in audit_svg(svg)["findings"] if f["code"] == "tool_watermark"] == []


# ---------------------------------------------------------------------------
# 4. Opt-in editorial rules (editorial=False default vs editorial=True)
# ---------------------------------------------------------------------------


def test_panel_letter_with_title_opt_in_svg_and_pdf(tmp_path: Path) -> None:
    # Backward compatibility: default audit_svg on "Panel a) Survival curve" MUST return 0 findings
    legacy_svg = _write_svg(
        tmp_path / "legacy.svg",
        '<text x="20" y="60" font-size="24"><tspan>Panel a)</tspan><tspan> Survival curve</tspan></text>',
        width="88mm",
        height="40mm",
        viewbox="0 0 880 400",
    )
    assert audit_svg(legacy_svg)["findings"] == []
    ed_legacy = audit_svg(legacy_svg, editorial=True)
    assert any(f["code"] == "panel_letter_with_title" and f["severity"] == "warning" for f in ed_legacy["findings"])

    # Pattern 1: single "A Study design..." banner
    banner_svg = _write_svg(
        tmp_path / "banner.svg",
        '<text x="16" y="24" font-size="11" font-weight="700">A Study design and cohort workflow</text>',
    )
    assert audit_svg(banner_svg)["findings"] == []
    assert any(
        f["code"] == "panel_letter_with_title" and f["severity"] == "warning"
        for f in audit_svg_editorial(banner_svg)["findings"]
    )

    # Pattern 2: standalone panel letter + adjacent title on same baseline
    adj_svg = _write_svg(
        tmp_path / "adjacent.svg",
        '<text x="14" y="22" font-size="11" font-weight="700">a</text>\n'
        '<text x="26" y="22" font-size="10" font-weight="600">Cohort stratification</text>',
    )
    assert audit_svg(adj_svg)["findings"] == []
    assert any(
        f["code"] == "panel_letter_with_title" and f["severity"] == "warning"
        for f in audit_svg(adj_svg, editorial=True)["findings"]
    )

    # Clean standalone panel letters without titles
    clean_svg = _write_svg(
        tmp_path / "clean_panels.svg",
        '<text x="10" y="18" font-size="11" font-weight="700">a</text>\n'
        '<text x="260" y="18" font-size="11" font-weight="700">b</text>\n'
        '<text x="100" y="260" font-size="8">A vs B</text>\n'
        '<text x="200" y="260" font-size="8">a = 0.05</text>',
    )
    assert audit_svg(clean_svg, editorial=True)["findings"] == []
    assert audit_svg_editorial(clean_svg)["findings"] == []

    # PDF opt-in editorial check
    banner_pdf = _write_pdf_lines(
        tmp_path / "banner.pdf",
        [(16, 24, "A Study design and cohort workflow", 10.0)],
    )
    assert [f for f in audit_pdf(banner_pdf, require_embedded_fonts=False)["findings"] if f["code"] == "panel_letter_with_title"] == []
    pdf_ed = audit_pdf(banner_pdf, require_embedded_fonts=False, editorial=True)
    assert any(f["code"] == "panel_letter_with_title" and f["severity"] == "warning" for f in pdf_ed["findings"])

    adj_pdf = _write_pdf_lines(
        tmp_path / "adjacent.pdf",
        [(14, 24, "b", 11.0), (26, 24, "Survival outcome", 10.0)],
    )
    pdf_adj_ed = audit_pdf(adj_pdf, require_embedded_fonts=False, editorial=True)
    assert any(f["code"] == "panel_letter_with_title" and f["severity"] == "warning" for f in pdf_adj_ed["findings"])


def test_decorative_divider_line_opt_in_and_false_positive_immunity(tmp_path: Path) -> None:
    # Defect 1: full-width horizontal neutral muted divider (>=55% width)
    h_svg = _write_svg(
        tmp_path / "h_divider.svg",
        '<line x1="20" y1="140" x2="490" y2="140" stroke="#CBD5E1" stroke-width="1"/>',
    )
    assert audit_svg(h_svg)["findings"] == []
    h_ed = audit_svg(h_svg, editorial=True)
    assert any(f["code"] == "decorative_divider_line" and f["severity"] == "warning" for f in h_ed["findings"])

    # Defect 2: inter-column vertical neutral muted divider (>=30% height)
    v_svg = _write_svg(
        tmp_path / "v_divider.svg",
        '<line x1="255" y1="30" x2="255" y2="250" stroke="#E2E8F0" stroke-width="0.8"/>',
    )
    v_ed = audit_svg_editorial(v_svg)
    assert any(f["code"] == "decorative_divider_line" and f["severity"] == "warning" for f in v_ed["findings"])

    # Clean fixture: short line, saturated data line, solid black line, line inside plot group, outer border
    clean_svg = _write_svg(
        tmp_path / "clean_lines.svg",
        '<line x1="20" y1="140" x2="200" y2="140" stroke="#CBD5E1" stroke-width="1"/>\n'
        '<line x1="20" y1="100" x2="490" y2="100" stroke="#0F4D92" stroke-width="1.5"/>\n'
        '<line x1="20" y1="120" x2="490" y2="120" stroke="#000000" stroke-width="1.0"/>\n'
        '<line x1="0" y1="10" x2="0" y2="270" stroke="#CBD5E1" stroke-width="1"/>\n'
        '<g class="axes"><line x1="20" y1="180" x2="490" y2="180" stroke="#CBD5E1" stroke-width="0.5"/></g>\n'
        '<svg x="10" y="10" width="490" height="120" viewBox="0 0 490 120">'
        '<line x1="10" y1="60" x2="480" y2="60" stroke="#CBD5E1" stroke-width="0.5"/>'
        "</svg>",
    )
    assert audit_svg(clean_svg, editorial=True)["findings"] == []


def test_uniform_rounded_cards_opt_in_and_false_positive_immunity(tmp_path: Path) -> None:
    # Defect: >=3 uniform light-filled stroked rounded cards
    cards_svg = _write_svg(
        tmp_path / "cards.svg",
        '<rect x="20" y="40" width="140" height="90" rx="8" fill="#F8FAFC" stroke="#CBD5E1" stroke-width="1"/>\n'
        '<rect x="180" y="40" width="140" height="90" rx="8" fill="#F8FAFC" stroke="#CBD5E1" stroke-width="1"/>\n'
        '<rect x="340" y="40" width="140" height="90" rx="8" fill="#F8FAFC" stroke="#CBD5E1" stroke-width="1"/>',
    )
    assert audit_svg(cards_svg)["findings"] == []
    cards_ed = audit_svg(cards_svg, editorial=True)
    assert any(f["code"] == "uniform_rounded_cards" and f["severity"] == "warning" for f in cards_ed["findings"])

    # Clean fixtures:
    # - only 2 cards
    # - 3 sharp CONSORT boxes (rx=0)
    # - 3 small legend badges
    # - 3 dark/saturated rounded bars
    # - 3 unstroked light rounded rects
    clean_svg = _write_svg(
        tmp_path / "clean_rects.svg",
        '<rect x="20" y="20" width="140" height="70" rx="6" fill="#F8FAFC" stroke="#CBD5E1"/>\n'
        '<rect x="180" y="20" width="140" height="70" rx="6" fill="#F8FAFC" stroke="#CBD5E1"/>\n'
        '<rect x="20" y="110" width="130" height="50" rx="0" fill="#FFFFFF" stroke="#334155"/>\n'
        '<rect x="170" y="110" width="130" height="50" rx="0" fill="#FFFFFF" stroke="#334155"/>\n'
        '<rect x="320" y="110" width="130" height="50" rx="0" fill="#FFFFFF" stroke="#334155"/>\n'
        '<g class="legend">'
        '<rect x="20" y="180" width="60" height="30" rx="4" fill="#F8FAFC" stroke="#CBD5E1"/>'
        '<rect x="90" y="180" width="60" height="30" rx="4" fill="#F8FAFC" stroke="#CBD5E1"/>'
        '<rect x="160" y="180" width="60" height="30" rx="4" fill="#F8FAFC" stroke="#CBD5E1"/>'
        "</g>\n"
        '<rect x="20" y="220" width="16" height="10" rx="3" fill="#F8FAFC" stroke="#CBD5E1"/>\n'
        '<rect x="40" y="220" width="16" height="10" rx="3" fill="#F8FAFC" stroke="#CBD5E1"/>\n'
        '<rect x="60" y="220" width="16" height="10" rx="3" fill="#F8FAFC" stroke="#CBD5E1"/>\n'
        '<rect x="250" y="180" width="70" height="40" rx="6" fill="#0F4D92" stroke="#0F4D92"/>\n'
        '<rect x="330" y="180" width="70" height="40" rx="6" fill="#0F4D92" stroke="#0F4D92"/>\n'
        '<rect x="410" y="180" width="70" height="40" rx="6" fill="#0F4D92" stroke="#0F4D92"/>\n'
        '<rect x="250" y="230" width="70" height="40" rx="6" fill="#EFF6FF" stroke="none"/>\n'
        '<rect x="330" y="230" width="70" height="40" rx="6" fill="#EFF6FF" stroke="none"/>\n'
        '<rect x="410" y="230" width="70" height="40" rx="6" fill="#EFF6FF" stroke="none"/>',
    )
    assert audit_svg(clean_svg, editorial=True)["findings"] == []


def test_audit_outputs_passes_editorial_flag(tmp_path: Path) -> None:
    svg = _write_svg(
        tmp_path / "banner_out.svg",
        '<text x="16" y="24" font-size="11" font-weight="700">A Study design</text>',
    )
    default_out = audit_outputs([svg])
    assert findings_summary(default_out["reports"])["warning"] == 0

    ed_out = audit_outputs([svg], editorial=True)
    assert findings_summary(ed_out["reports"])["warning"] >= 1
    assert any(f["code"] == "panel_letter_with_title" for f in ed_out["reports"][0]["findings"])
