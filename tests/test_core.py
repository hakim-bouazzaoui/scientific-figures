from __future__ import annotations

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

from scifig.layout import panel_bbox_points
from scifig.qc import audit_repro_lock, repro_lock
from scifig.style import PALETTE, FigureStyle, apply_publication_style, is_dark


def test_house_palette_anchor_colors() -> None:
    assert PALETTE["blue_main"] == "#0F4D92"
    assert PALETTE["green_3"] == "#8BCF8B"
    assert PALETTE["red_strong"] == "#B64342"


def test_publication_style_sets_spines_and_svg_text() -> None:
    apply_publication_style(FigureStyle())
    assert matplotlib.rcParams["axes.spines.top"] is False
    assert matplotlib.rcParams["axes.spines.right"] is False
    assert matplotlib.rcParams["svg.fonttype"] == "none"


def test_luminance_helper() -> None:
    assert is_dark("#000000") is True
    assert is_dark("#FFFFFF") is False


def test_panel_bbox_points_returns_physical_boxes() -> None:
    fig, axes = plt.subplots(1, 2, figsize=(6, 3), dpi=100)
    boxes = panel_bbox_points(fig, axes)
    assert set(boxes) == {"0", "1"}
    assert boxes["0"][2] > boxes["0"][0]
    assert boxes["0"][3] > boxes["0"][1]
    plt.close(fig)


def test_repro_lock_detects_no_drift(tmp_path) -> None:
    data = tmp_path / "data.txt"
    data.write_text("stable", encoding="utf-8")
    lock = repro_lock(data_files=[data])
    assert audit_repro_lock(lock) == []


def test_repro_lock_detects_drift(tmp_path) -> None:
    data = tmp_path / "data.txt"
    data.write_text("before", encoding="utf-8")
    lock = repro_lock(data_files=[data])
    data.write_text("after", encoding="utf-8")
    assert audit_repro_lock(lock)
