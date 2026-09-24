"""Optional PowerPoint-native figure composition."""

from __future__ import annotations

from pathlib import Path
from typing import Iterable


def compose_pptx(
    figures: Iterable[str | Path],
    output: str | Path,
    *,
    titles: Iterable[str] | None = None,
    widescreen: bool = True,
) -> Path:
    try:
        from pptx import Presentation
        from pptx.util import Inches, Pt
    except ImportError as exc:
        raise RuntimeError("python-pptx is required for PPTX-native composition") from exc
    paths = [Path(path) for path in figures]
    if not paths:
        raise ValueError("at least one figure is required")
    for path in paths:
        if not path.is_file():
            raise FileNotFoundError(path)
        if path.suffix.lower() not in {".png", ".jpg", ".jpeg"}:
            raise ValueError("PPTX-native composition currently accepts raster PNG/JPEG figures; prefer transparent PNG generated from the same render spec")
    title_list = list(titles or [])
    prs = Presentation()
    if widescreen:
        prs.slide_width = Inches(13.333)
        prs.slide_height = Inches(7.5)
    blank = prs.slide_layouts[6]
    for index, path in enumerate(paths):
        slide = prs.slides.add_slide(blank)
        has_title = index < len(title_list) and bool(title_list[index])
        if has_title:
            box = slide.shapes.add_textbox(Inches(0.6), Inches(0.25), Inches(12.1), Inches(0.55))
            paragraph = box.text_frame.paragraphs[0]
            paragraph.text = title_list[index]
            paragraph.font.name = "Arial"
            paragraph.font.size = Pt(24)
        top = Inches(0.9 if has_title else 0.35)
        max_w = Inches(12.23)
        max_h = prs.slide_height - top - Inches(0.35)
        picture = slide.shapes.add_picture(str(path), Inches(0.55), top)
        scale = min(max_w / picture.width, max_h / picture.height)
        picture.width = int(picture.width * scale)
        picture.height = int(picture.height * scale)
        picture.left = int((prs.slide_width - picture.width) / 2)
    target = Path(output)
    target.parent.mkdir(parents=True, exist_ok=True)
    prs.save(target)
    return target
