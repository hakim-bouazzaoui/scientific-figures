from __future__ import annotations

import pytest

from scifig.palette import canonical_palette_sha256, validate_paper_palette


def valid_palette() -> dict:
    return {
        "schema_version": 1,
        "palette_id": "paper-v1",
        "paper_id": "paper-a",
        "status": "draft",
        "semantic": {"focal": "#0F4D92", "neutral": "#CFCECE"},
    }


def test_valid_palette_hash_is_stable() -> None:
    palette = valid_palette()
    first = canonical_palette_sha256(palette)
    second = canonical_palette_sha256(dict(reversed(list(palette.items()))))
    assert first == second
    assert len(first) == 64


def test_invalid_color_is_rejected() -> None:
    palette = valid_palette()
    palette["semantic"]["focal"] = "blue"
    with pytest.raises(ValueError):
        validate_paper_palette(palette)
