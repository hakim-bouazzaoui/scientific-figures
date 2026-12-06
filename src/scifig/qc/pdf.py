"""PDF text, font embedding, typography, collision, and opt-in editorial QC primitives."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from .common import _finding, sha256_file
from .editorial import audit_pdf_editorial_page, audit_text_hygiene


def _rect_overlap(
    a: tuple[float, float, float, float],
    b: tuple[float, float, float, float],
) -> tuple[float, float, float]:
    width = min(a[2], b[2]) - max(a[0], b[0])
    height = min(a[3], b[3]) - max(a[1], b[1])
    area = max(0.0, width) * max(0.0, height)
    return max(0.0, width), max(0.0, height), area


def _inset_word_box(
    box: tuple[float, float, float, float],
) -> tuple[float, float, float, float]:
    inset = 0.16 * (box[3] - box[1])
    return (box[0], box[1] + inset, box[2], box[3] - inset)


def audit_pdf(
    path: str | Path,
    *,
    require_embedded_fonts: bool = True,
    collision_area_pt2: float = 1.0,
    qa_overlay_path: str | Path | None = None,
    editorial: bool = False,
) -> dict[str, Any]:
    """Audit PDF text extraction, fonts, replacement glyphs, typography, dimensions, and text collisions."""

    try:
        import pymupdf
    except ImportError as exc:  # pragma: no cover
        raise RuntimeError(
            "PDF QC requires PyMuPDF; install scientific-figures[qc]"
        ) from exc

    target = Path(path)
    if not target.is_file() or target.stat().st_size == 0:
        return {
            "path": str(target),
            "kind": "pdf",
            "findings": [
                _finding(
                    "error",
                    "missing_or_empty",
                    "PDF output is missing or empty",
                )
            ],
        }

    doc = pymupdf.open(target)
    findings: list[dict[str, Any]] = []
    font_records: dict[tuple[int, str], dict[str, Any]] = {}
    collision_boxes: list[
        tuple[int, tuple[float, float, float, float]]
    ] = []
    total_text_chars = 0
    font_sizes: list[float] = []

    if len(doc) > 0:
        first_rect = doc[0].rect
        width_mm = round(first_rect.width * 25.4 / 72.0, 2)
        height_mm = round(first_rect.height * 25.4 / 72.0, 2)
    else:
        width_mm = 0.0
        height_mm = 0.0

    for page_index, page in enumerate(doc):
        text = page.get_text("text") or ""
        total_text_chars += len(text)
        if "\ufffd" in text:
            findings.append(
                _finding(
                    "error",
                    "replacement_glyph",
                    f"Unicode replacement glyph found on page {page_index + 1}",
                    page=page_index + 1,
                )
            )

        for raw_line in text.splitlines():
            line_text = raw_line.strip()
            if line_text:
                findings.extend(
                    audit_text_hygiene(
                        line_text,
                        source="pdf",
                        page=page_index + 1,
                    )
                )

        text_dict = page.get_text("dict") or {}
        for block in text_dict.get("blocks", []):
            if block.get("type") != 0:
                continue
            for line in block.get("lines", []):
                for span in line.get("spans", []):
                    if str(span.get("text", "")).strip():
                        size = span.get("size")
                        if size is not None and float(size) > 0:
                            font_sizes.append(float(size))

        if editorial:
            findings.extend(
                audit_pdf_editorial_page(text_dict, page_number=page_index + 1)
            )

        for font in page.get_fonts(full=True):
            xref = int(font[0])
            basefont = str(font[3]) if len(font) > 3 else "unknown"
            key = (xref, basefont)
            if key in font_records:
                continue
            embedded = False
            if xref > 0:
                try:
                    extracted = doc.extract_font(xref)
                    embedded = bool(
                        extracted and len(extracted) >= 4 and extracted[3]
                    )
                except Exception:
                    embedded = False
            font_records[key] = {
                "xref": xref,
                "basefont": basefont,
                "embedded": embedded,
            }
            if require_embedded_fonts and not embedded:
                findings.append(
                    _finding(
                        "warning",
                        "font_not_embedded",
                        f"font {basefont!r} is not embedded",
                        page=page_index + 1,
                        font=basefont,
                        xref=xref,
                    )
                )

        words = page.get_text("words") or []
        word_boxes: list[tuple[float, float, float, float, str]] = []
        for word in words:
            x0, y0, x1, y1 = map(float, word[:4])
            label = str(word[4])
            if not label.strip():
                continue
            word_boxes.append((x0, y0, x1, y1, label))
            rect = page.rect
            if (
                x0 < -0.5
                or y0 < -0.5
                or x1 > rect.width + 0.5
                or y1 > rect.height + 0.5
            ):
                findings.append(
                    _finding(
                        "warning",
                        "text_outside_page",
                        f"text {label!r} extends outside page bounds",
                        page=page_index + 1,
                        text=label,
                    )
                )

        for index, first in enumerate(word_boxes):
            box_a = first[:4]
            inset_a = _inset_word_box(box_a)
            area_a = max(
                0.0,
                (inset_a[2] - inset_a[0]) * (inset_a[3] - inset_a[1]),
            )
            for second in word_boxes[index + 1 :]:
                box_b = second[:4]
                inset_b = _inset_word_box(box_b)
                _, _, area = _rect_overlap(inset_a, inset_b)
                if area <= collision_area_pt2:
                    continue
                area_b = max(
                    0.0,
                    (inset_b[2] - inset_b[0]) * (inset_b[3] - inset_b[1]),
                )
                if (
                    min(area_a, area_b) <= 0
                    or area / min(area_a, area_b) < 0.08
                ):
                    continue
                findings.append(
                    _finding(
                        "warning",
                        "text_collision",
                        f"overlapping text: {first[4]!r} / {second[4]!r}",
                        page=page_index + 1,
                        overlap_area_pt2=round(area, 3),
                    )
                )
                collision_boxes.extend(
                    [
                        (page_index, tuple(box_a)),
                        (page_index, tuple(box_b)),
                    ]
                )

    if total_text_chars == 0:
        findings.append(
            _finding(
                "warning",
                "no_extractable_text",
                "PDF contains no extractable text; text may have been outlined or rasterized",
            )
        )

    overlay_written = None
    if qa_overlay_path and collision_boxes:
        overlay_doc = pymupdf.open(target)
        for page_index, box in collision_boxes:
            page = overlay_doc[page_index]
            rect = pymupdf.Rect(*box)
            annot = page.add_rect_annot(rect)
            annot.set_colors(stroke=(1, 0, 0))
            annot.set_border(width=0.8)
            annot.update()
        overlay_target = Path(qa_overlay_path)
        overlay_target.parent.mkdir(parents=True, exist_ok=True)
        overlay_doc.save(overlay_target)
        overlay_doc.close()
        overlay_written = str(overlay_target)

    page_count = len(doc)
    doc.close()
    return {
        "path": str(target),
        "kind": "pdf",
        "sha256": sha256_file(target),
        "page_count": page_count,
        "width_mm": width_mm,
        "height_mm": height_mm,
        "min_font_pt": round(min(font_sizes), 2) if font_sizes else None,
        "max_font_pt": round(max(font_sizes), 2) if font_sizes else None,
        "extractable_text_chars": total_text_chars,
        "fonts": sorted(
            font_records.values(),
            key=lambda item: (item["basefont"], item["xref"]),
        ),
        "qa_overlay": overlay_written,
        "findings": findings,
    }
