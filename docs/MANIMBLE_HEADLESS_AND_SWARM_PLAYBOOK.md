# Headless Manimble, BioCartoon Curation, Parallel Multi-Agent Authoring, and Anti-Slop Gates

Operational playbook capturing the verified workflow for building publication-grade scientific slide decks and schematic plates with **Manimble** (`pachterlab/Manimble`) and **BioCartoon** (`biocartoon`), without requiring the interactive macOS `Manimble.app` GUI to be open.

Read alongside [`EXTERNAL_RESOURCES_MANIMBLE_BIOCARTOON.md`](EXTERNAL_RESOURCES_MANIMBLE_BIOCARTOON.md) and [`../references/editorial-illustration.md`](../references/editorial-illustration.md).

---

## 1. Fast Deterministic Local Setup on macOS Apple Silicon (`arm64`)

Setting up Manim + Manimble + BioCartoon cleanly once takes under two minutes when three platform-specific traps are handled upfront.

### 1.1 Environment and Homebrew C Header Resolution (`pycairo` / `xcb/xcb.h`)

On Apple Silicon macOS with Homebrew, `pycairo` compiles against `/opt/homebrew/Cellar/cairo/.../include/cairo/cairo-xcb.h`, which includes `<xcb/xcb.h>` from `/opt/homebrew/include`. Standard `cairo.pc` omits `-I/opt/homebrew/include`, causing `fatal error: 'xcb/xcb.h' file not found` if `CFLAGS` or `pkg-config` are left unconfigured. In addition, `cairosvg` requires `DYLD_FALLBACK_LIBRARY_PATH` to locate `libcairo.2.dylib`.

```bash
uv venv --python 3.12 .mb_venv
export PATH="$PWD/.mb_venv/bin:/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin"
export PKG_CONFIG_PATH="/opt/homebrew/lib/pkgconfig:/opt/homebrew/share/pkgconfig"
export CFLAGS="-I/opt/homebrew/include"
export LDFLAGS="-L/opt/homebrew/lib"
export DYLD_FALLBACK_LIBRARY_PATH="/opt/homebrew/lib:/usr/local/lib"

uv pip install --python .mb_venv/bin/python \
  "biocartoon>=1.0.0" "manim==0.21.0" "manim-slides==5.7.0" \
  Pillow python-pptx svgelements cairosvg matplotlib
```

If `pkg-config` is missing on a minimal developer setup, place a small executable shim at `.mb_venv/bin/pkg-config` that reads `/opt/homebrew/lib/pkgconfig/<pkg>.pc` and appends `-I/opt/homebrew/include` to `--cflags` and `-L/opt/homebrew/lib` to `--libs`.

### 1.2 Pillow 13 Compatibility Patch (`pilcompat`)

`manim==0.21.0` uses legacy Pillow image helpers removed in `Pillow>=13`. Always call Manimble's compatibility shim **before** importing `manim`:

```python
from manimble import pilcompat
pilcompat.install()
import manim
```

### 1.3 Offline BioCartoon Catalog Sync and Visual Contact-Sheet Selection

Two operational rules prevent wasted network calls and mismatched icons:

1. **Never pass `--db <nonexistent_path>` or `BIOCARTOON_DB` before syncing.** When `BIOCARTOON_DB` points to a file that does not exist yet, `biocartoon sync` exits with an error. Instead, set `HOME` (or use the user's default cache directory) and run `biocartoon sync` once. Every subsequent `biocartoon search` and `biocartoon get` then runs offline against that cached SQLite database.
2. **Never trust text search rank blindly; always render a visual contact sheet.** Text searches frequently return text-pill pathway nodes (e.g. Reactome `RORA` label boxes) or unrelated proteins (`Lin28 B` for `cancer cell`). Batch-fetch the top 2–3 candidates per biological concept (filtering out cartoon emoji sets such as `openmoji`, `noto`, and `twemoji`, and avoiding `SA`/`NC`/`ND` licenses when `PD`/`CC0`/`CC-BY` equivalents exist), run Manimble's `svg_icon.prepare`, composite a contact sheet (`bc_sheet.png`), and **inspect the contact sheet visually** before exposing curated IDs to slide modules.

```python
from manimble import pilcompat, svg_icon
import cairosvg

pilcompat.install()

# 1. Always generate a high-resolution RGBA PNG reference (768 px wide)
cairosvg.svg2png(url=raw_svg_path, write_to=png_out_path, output_width=768)

# 2. Ask Manimble's normalizer to rewrite even-odd holes and stroke widths,
#    then verify Manim's Camera render against the PNG (IoU > 0.9, off < 0.03).
prep = svg_icon.prepare({
    "svg": raw_svg_path,
    "png": png_out_path,
    "out": manim_svg_out_path,
})
# When prep["ok"] is True, load via SVGMobject(manim_svg_out_path, use_svg_cache=False)
# scaled with .scale(target_h / m.height, scale_stroke=True).
# Otherwise load png_out_path via ImageMobject(png_out_path).
```

---

## 2. Headless Frame Rendering, Bounds Verification, and Native PPTX/PDF Export

You do **not** need `Manimble.app` open to render slides, run geometric QC, or produce editable PowerPoint and widescreen PDF deliverables.

### 2.1 Why `Scene.render` Replaces `Slide.render` During Fast Static Verification

Calling `manim_slides.Slide.render()` with `write_to_movie=False` raises `ValueError: Cannot merge an empty list of files!` inside `Slide._save_slides` because no `.mp4` clip was written. Calling `manim.Scene.render(scene)` directly renders the final 1920×1080 frame into `scene.renderer.camera.get_image()` in under one second per slide while preserving `Slide` subclass inheritance for Manimble compatibility:

```python
from manim import Scene, config, tempconfig

with tempconfig({
    "pixel_width": 1920,
    "pixel_height": 1080,
    "frame_rate": 30,
    "background_color": "#FFFFFF",
    "media_dir": "/tmp/manimble_media_check",
    "save_last_frame": True,
    "write_to_movie": False,
    "disable_caching": True,
    "verbosity": "ERROR",
}):
    scene = MySlideClass()
    Scene.render(scene)
    img = scene.renderer.camera.get_image()
    img.save(out_png_path)

    # Automatic frame-bounds gate (16:9 Manim frame is 14.222 x 8.0 units)
    fw, fh = config.frame_width / 2.0, config.frame_height / 2.0
    for m in scene.mobjects:
        if m.width <= 0 or m.height <= 0:
            continue
        assert m.get_left()[0] >= -fw - 0.05 and m.get_right()[0] <= fw + 0.05
        assert m.get_bottom()[1] >= -fh - 0.05 and m.get_top()[1] <= fh + 0.05
```

### 2.2 Headless Editable `.pptx` and Widescreen `.pdf` Export

Manimble's Python backend (`engine/manimble/`) exposes its `Manimble` project orchestrator and `export.build_pptx` directly:

```python
from PIL import Image
from manimble.core import Manimble
from manimble import export as mb_export

# 1. Widescreen 16:9 PDF (1920x1080 at 144 DPI = 960 x 540 pt exact slide geometry)
frames = [Image.open(p).convert("RGB") for p in ordered_png_paths]
frames[0].save("deck.pdf", "PDF", resolution=144.0, save_all=True, append_images=frames[1:], quality=95)

# 2. Native Manimble editable PowerPoint (.pptx: real editable text boxes + positioned sprites)
app = Manimble(deck=str(deck_dir), python=str(venv_python), cache="/tmp/manimble_export_cache")
try:
    res = mb_export.build_pptx(app, "deck.pptx", builds=False, editable=True)
    if not res.get("ok"):
        res = mb_export.build_pptx(app, "deck.pptx", builds=False, editable=False)
finally:
    app.close()
```

---

## 3. Parallel Multi-Agent Authoring Architecture (2 to 3 Slides Max per Subagent)

Once the shared theme and assets are ready, authoring a 40-slide scientific or teaching deck drops from hours to ~3 minutes when split across parallel subagents under strict isolation rules:

1. **Modularize `deck/` into independent `.py` files ordered by `deck/order.txt`.** Manimble's `Project` scanner discovers `Slide` subclasses across all `.py` files in `deck/` (`s01_intro.py`, `s02_mechanism.py`, `s03_qcm01.py`, ...) and orders them according to `deck/order.txt`. Assign **2 to 3 slides maximum per subagent**, one `.py` file per subagent, so parallel workers never touch the same file and never edit `common.py`.
2. **Lock `common.py`, `CATALOG.md`, `SLIDE_SPEC.md`, and 1 visual smoke-test slide BEFORE launching subagents.** Verify font metrics, wrapping helpers, image sizing, and margins on the densest slide first so subagents inherit tested primitives rather than improvising coordinates.
3. **Mirror `.engine/manimble` and `.mb_venv` inside the shared workspace (with `/tmp` for `media_dir`).** Sandboxed subagents running in separate conversation contexts cannot read or write another agent's private scratch directory. Placing the lightweight `manimble` package and virtualenv inside the project workspace (git-ignored) allows every subagent to run `render_slides.py` and visually inspect its own PNG renders inside the standard sandbox with zero permission prompts.
4. **Require two-level visual verification.** Every subagent must inspect its own 1920×1080 PNG renders and fix collisions before reporting completion; the coordinator then generates multi-slide contact sheets (`qc_sheet_*.png`) across the entire assembled deck before final export.

---

## 4. Mandatory Anti-LLM and Anti-Slop Gates for Scientific Slides and Schematics

AI-generated presentations fail scientific peer credibility when they exhibit recognizable LLM typographic habits, meta-commentary, or pastel card clutter. Enforce these rules both in prose authoring and via an AST string-literal linter in `render_slides.py`.

### 4.1 Typographic and Textual Bans (Block at Build Time)

Scan all Python string literals in `deck/s*.py` via `ast.parse` and fail the build if any of the following appear on slides:

- **Em-dashes (`—`, `U+2014`) and en-dashes (`–`, `U+2013`)**: write standard hyphens (`2025-2026`, `CDK7-Cyclin H`, `APC/C-cdc20`) or natural prose connectors (`5 à 10 %`, `from 5 to 10%`).
- **Decorative middle dots (`·`, `U+00B7`), vertical pipe separators (`|`), and ASCII arrows (`->`, `=>`, `<->`)**: draw real vector `Arrow` / `Line` mobjects in diagrams; use plain periods, commas, or colons in text.
- **Internal source brackets and raw audit notes on student/audience slides**: never print `[Poly p. 5]`, `[Oral 00:22]`, `[Slide 17]`, or verbose bibliographic strings under every figure. Keep detailed page/timestamp provenance in speaker notes or a companion instructor guide; at most place a discreet 3–4 word italic source label (`Cours Apoptose, diapositive 90`) beneath an excerpted figure.
- **Top eyebrow headers and meta-scaffolding banners**: ban `"Part I · ... · OFFICIAL ANSWER: BE"`, `"METHODOLOGY"`, `"OFFICIAL SUMMARY"`, `"CHECKLIST"`, `"Your turn (45 s)"` / `"À vous (45 s)"`, `"Recommended duration: ~30 min"` / `"Durée conseillée"`, `"Session format: 1h30..."` / `"Format séance"`.
- **Tutoring / LLM coaching slogans**: ban `"Key takeaway:"` / `"À retenir"`, `"Recurring trap:"` / `"Piège"`, `"Tip:"` / `"Astuce"`, `"Exam method:"` / `"Méthode"`, `"What counts on the exam"`. Write direct scientific statements instead.

### 4.2 Visual and Layout Anti-Slop Rules

- **Pure `#FFFFFF` background with sober academic hierarchy**: near-black primary text (`#1D1D1F`), muted slate secondary text (`#525B68`), deep navy (`#1B365D`), and a single institutional accent (e.g. `#EE7203` short underline rule beneath the left-aligned slide title + `#E5E8EE` baseline).
- **Zero traffic-light boxes and zero card mosaics**: never stack pastel green/red rectangles (`#E8F5E9` / `#FFEBEE`), 4-card or 8-card rounded gray grids, or colored header pill badges. Distinguish true/false items solely via clean typographic labels (`A. Vrai.` in muted forest green `#256B36`, `B. Faux.` in muted brick `#A63228`) separated by whisper-thin `#E5E8EE` hairlines.
- **Booktabs tables only**: summary grids use pure white backgrounds with three horizontal rules (top rule, header rule, bottom rule) and subtle row hairlines — never spreadsheet-colored cells.
- **Hybrid evidence-vs-synthesis asset discipline**: on slides presenting primary experimental evidence, clinical images, or official lecture figures, keep the authentic figure clean and uncluttered on one side without adding decorative icons. Reserve custom **Manimble vector + BioCartoon** compositions for initial overview, section divider, and mechanistic synthesis slides where spatial topology (membranes, compartments, complexes, arrows, inhibition T-bars) genuinely aids comprehension.
