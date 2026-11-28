"""Pure-Python TrueType (.ttf) advance-width metrics for deterministic SVG/panel layout without a browser."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
import struct


class TTFMetrics:
    """Minimal binary TTF parser reading head, hhea, maxp, hmtx, and format-4 cmap tables."""

    def __init__(self, path: str | Path) -> None:
        data = Path(path).read_bytes()
        num_tables = struct.unpack(">H", data[4:6])[0]
        tables: dict[bytes, tuple[int, int]] = {}
        for index in range(num_tables):
            base = 12 + 16 * index
            tag = data[base : base + 4]
            offset, length = struct.unpack(">II", data[base + 8 : base + 16])
            tables[tag] = (offset, length)

        head_off, _ = tables[b"head"]
        self.upem: int = struct.unpack(">H", data[head_off + 18 : head_off + 20])[0]

        hhea_off, _ = tables[b"hhea"]
        num_hmetrics = struct.unpack(">H", data[hhea_off + 34 : hhea_off + 36])[0]

        maxp_off, _ = tables[b"maxp"]
        num_glyphs = struct.unpack(">H", data[maxp_off + 4 : maxp_off + 6])[0]

        hmtx_off, _ = tables[b"hmtx"]
        advances = [
            struct.unpack(">H", data[hmtx_off + 4 * i : hmtx_off + 4 * i + 2])[0]
            for i in range(num_hmetrics)
        ]
        if num_glyphs > num_hmetrics and advances:
            advances.extend([advances[-1]] * (num_glyphs - num_hmetrics))
        self.advances = advances
        self.cmap = self._read_cmap_format4(data, tables[b"cmap"][0])

    @staticmethod
    def _read_cmap_format4(data: bytes, cmap_off: int) -> dict[int, int]:
        num_sub = struct.unpack(">H", data[cmap_off + 2 : cmap_off + 4])[0]
        sub_off = None
        for index in range(num_sub):
            rec = cmap_off + 4 + 8 * index
            pid, eid, rel_off = struct.unpack(">HHI", data[rec : rec + 8])
            if (pid == 3 and eid in (1, 10)) or pid == 0:
                candidate = cmap_off + rel_off
                if struct.unpack(">H", data[candidate : candidate + 2])[0] == 4:
                    sub_off = candidate
                    if pid == 3 and eid == 1:
                        break
        if sub_off is None:
            return {}

        seg_x2 = struct.unpack(">H", data[sub_off + 6 : sub_off + 8])[0]
        seg_count = seg_x2 // 2
        pos = sub_off + 14
        ends = struct.unpack(f">{seg_count}H", data[pos : pos + seg_x2])
        pos += seg_x2 + 2
        starts = struct.unpack(f">{seg_count}H", data[pos : pos + seg_x2])
        pos += seg_x2
        deltas = struct.unpack(f">{seg_count}h", data[pos : pos + seg_x2])
        pos += seg_x2
        ro_base = pos
        range_offsets = struct.unpack(f">{seg_count}H", data[pos : pos + seg_x2])

        mapping: dict[int, int] = {}
        for idx in range(seg_count):
            for codepoint in range(starts[idx], min(ends[idx], 0xFFFE) + 1):
                if range_offsets[idx] == 0:
                    glyph = (codepoint + deltas[idx]) & 0xFFFF
                else:
                    addr = ro_base + 2 * idx + range_offsets[idx] + 2 * (codepoint - starts[idx])
                    glyph = struct.unpack(">H", data[addr : addr + 2])[0]
                    if glyph:
                        glyph = (glyph + deltas[idx]) & 0xFFFF
                mapping[codepoint] = glyph
        return mapping

    def text_width(self, text: str, font_size: float) -> float:
        """Return horizontal advance width in the same units as ``font_size`` (pt or mm)."""
        if not self.advances:
            return len(text) * font_size * 0.55
        total = 0
        for ch in text:
            glyph = self.cmap.get(ord(ch), 0)
            total += self.advances[glyph] if glyph < len(self.advances) else self.advances[-1]
        return total * font_size / self.upem


@lru_cache(maxsize=16)
def load_ttf_metrics(path: str) -> TTFMetrics:
    return TTFMetrics(path)
