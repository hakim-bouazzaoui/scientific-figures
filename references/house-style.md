# Default quantitative house style & cross-backend design tokens

The default style is a clean-room implementation of editorial conventions observed across `ChenLiu-1996/figures4papers` combined with cross-backend design tokens (`scifig.tokens` and `r/scifig_theme.R`). Upstream repositories remain visual references only; this project never copies upstream source code.

## 7-Layer Style Resolution Precedence (`scifig.tokens`)

All styling resolves through one deterministic, zero-Matplotlib token module (`src/scifig/tokens.py`), from lowest to highest precedence:

1. `house` (`styles/house-figures4papers.yaml`)
2. `domain_profile` (`styles/domain/biomedical.yaml` — never locks dimensions, fonts, or palette)
3. `medium_profile` (`styles/medium/{manuscript,slides,poster,web}.yaml`)
4. `journal_preset` (`fignimble_journals.py`)
5. verified `journal_profile` (`.scifig/journals/<journal>.json`)
6. frozen `paper_palette` (`.scifig/paper-palette.yaml`)
7. explicit figure `exceptions` / `style_overrides` (Layer 7 `rc_overrides` win unconditionally)

Bridge the exact same `StyleTokens` JSON across every engine:
- **Matplotlib**: `to_matplotlib_rc(tokens)` inside `with mpl.rc_context(...):`.
- **R (`ggplot2`, `consort`, `ggalluvial`, `ggsurvfit`, etc.)**: `write_style_tokens(tokens, path)` -> `r/scifig_theme.R` (`scifig_load_tokens()`, `theme_scifig()`, `theme_scifig_void()`, `scale_color_scifig()`, `scale_fill_scifig()`, `scifig_pt()`, `scifig_lwd()`).

---

## Typography & Physical Sizing

Default metric-exact sans-serif stack:

```text
Arial -> Liberation Sans -> Helvetica -> DejaVu Sans -> sans-serif
```

- **Target physical manuscript scale (`StyleTokens` / `r/scifig_theme.R`)**:
  - `panel_label_pt`: `11.0 pt` bold standalone letter (`a`, `b`, `c`);
  - `title_pt`: `8.5 pt` (avoid multi-panel subplot banners);
  - `base_pt`: `7.5 pt`; `axis_title_pt`: `7.2 pt`; `axis_text_pt` / `legend_pt`: `6.8 pt`; `annotation_pt`: `6.5 pt`;
  - hard legibility floor `min_font_pt`: `5.5–6.0 pt` at final column width.
- **Unscaled Matplotlib draft scale**: when rendering oversized Matplotlib drafts prior to physical scaling, `styles/house-figures4papers.yaml` scales proportionally (`15–16 pt` general default; `24 pt` for intentionally wide comparison figures). Always inspect the actual final-size output.
- **Exact R unit parity**: in `ggplot2`, convert journal points via `scifig_pt(pt)` (`pt / ggplot2::.pt`) for `geom_text` and `scifig_lwd(pt)` (`pt / ((72.27 / 25.4) * 0.75)`) for `linewidth`.
- **Editable embedded text**: keep `pdf.fonttype: 42`, `ps.fonttype: 42`, `svg.fonttype: "none"` in Matplotlib and `svglite::svglite(..., system_fonts = scifig_svglite_fonts(tokens))` in R. Prefer native Unicode symbols (`–`, `−`, `±`, `≥`, `×`, `λ`, `α`, `→`) over raw TeX `$...$` when strict TrueType sans-serif embedding is audited.
- **Anti-LLM-tic typography hygiene**: zero em-dashes (`—`), zero space-padded ` · ` / ` | ` / ` -- `, zero ASCII arrows (`->`, `=>`), zero placeholders (`TBD`, `TODO`), and zero tool watermarks.

---

## Disciplined 2-Hue + Neutral Ink Hierarchy

Great editorial figures rely on **neutral ink structure** so color carries true scientific meaning rather than decoration:

### Neutral Slate Ink Scale (`StyleTokens.colors.neutrals`)
| Role | Hex | Usage |
|---|---|---|
| `ink` | `#111827` | Primary text, panel letters, key numeric labels |
| `slate_dark` | `#1E293B` | Box outlines (`consort`), 2D orthographic icon strokes, primary curves |
| `slate_mid` | `#475569` | Axis titles, arrows, muted context series |
| `slate_muted` | `#64748B` | Secondary annotations, non-significant points |
| `hairline` | `#CBD5E1` | Open axis spines, ticks, subtle borders |
| `grid` | `#F1F5F9` | Optional light reference gridlines |
| `bg_tint` | `#F8FAFC` | Subtle icon interior fills (never uniform rounded card mosaics) |
| `white` | `#FFFFFF` | Plate canvas background (nested panels stay `transparent`) |

### 2-Hue Restraint + Extended House Palette
By default, build every figure around **neutral ink + 1 to 2 high-contrast semantic accent hues** (for example, `#0F4D92` primary deep blue + `#B64342` crimson or `#1F7A8C` deep teal). Expand to the full discrete cycle or perceptually uniform colormaps (`scico::batlow`/`vik`/`roma`, `viridisLite`) **only** when the underlying data genuinely has 3+ distinct experimental categories or continuous numeric fields.

| Role/name | Hex |
|---|---|
| `blue_main` (`primary`) | `#0F4D92` |
| `blue_secondary` | `#3775BA` |
| `green_1` | `#DDF3DE` |
| `green_2` | `#AADCA9` |
| `green_3` | `#8BCF8B` |
| `red_1` | `#F6CFCB` |
| `red_2` | `#E9A6A1` |
| `red_strong` (`secondary`) | `#B64342` |
| `neutral` | `#CFCECE` |
| `highlight` | `#FFD700` |
| `teal` (`accent`) | `#1F7A8C` / `#42949E` |
| `violet` | `#5B4B8A` / `#9A4D8E` |

Additional project neutrals: `#767676`, `#4D4D4D`, `#272727`, and concept gray `#6F6F6F`.

Default semantics are a starting point, not biology: if red/green or specific clinical/genomic conventions already carry established biological meaning (loss/gain, responder/non-responder, COSMIC SBS6 classes), biology wins. Freeze an explicit `paper-palette.yaml` snapshot rather than forcing default roles.

---

## Axes, Strokes & Swiss Linework

For ordinary Cartesian quantitative figures:
- remove top and right spines (`open_axes = TRUE`);
- manuscript physical stroke weights (`StyleTokens.strokes`): `axis_pt: 0.55`, `tick_pt: 0.50`, `hairline_pt: 0.45`, `grid_pt: 0.35`, `box_pt: 0.70`, `line_pt: 0.90`, `errorbar_pt: 0.95` (for unscaled large-canvas Matplotlib drafts: `2.0–3.0 pt`);
- outward ticks (`tick_direction: "out"`, `tick_length_pt: 2.5`), frameless legends, and direct labels instead of decorative gridlines;
- crisp **miter joins** (`stroke-linejoin: miter`) on rectangular flow boxes (`consort`), bars, and Swiss technical linework.

Do not apply Cartesian spine rules mechanically to image panels, polar/radar plots, maps, genome browsers, or schematics.

---

## Bars, Lines, Uncertainty & Heatmaps

### Bars and Axis Limits
- Keep bars visually crisp; use `ggpattern`/hatching as redundant print/grayscale encodings when needed; alpha gradation of one hue is acceptable for ordered ablations when it does not imply a numeric scale.
- Never silently tighten y-axis limits to exaggerate bar differences. Declare axis policy in the Figure Contract: `zero_baseline` (default for magnitude bars), `bounded` (e.g., probability `0–1`), `data_range` (trends where zero is not a reference), `log` (multiplicative), or `manual` (documented scientific justification).

### Lines and Uncertainty
- Keep 2–4 primary curves per axis; demote context trajectories to muted slate (`gghighlight`).
- Use restrained low-alpha uncertainty ribbons and **always label the exact uncertainty statistic** (`SD`, `SEM`, `IQR`, `CI95`, `66%/95% CrI`, `range`).

### Heatmaps
- Select colormaps by data semantics (`scico::batlow`/`viridis` for sequential; `scico::vik` with an explicit center for diverging; `scico::romaO` for cyclic) — never rainbow/jet.
- Switch cell annotation text between dark ink and white based on cell luminance; document row/column scaling explicitly.

---

## Swiss Outer-Grid Layout, 2D Icons & Export

- **Swiss outer-grid alignment**: align panel edges, panel-letter rails, and gutters (`gap_mm`) to a crisp outer grid with generous whitespace. Never draw horizontal/vertical divider lines (`decorative_divider_line`) or wrap panels in identical light-filled stroked rounded cards (`uniform_rounded_cards`).
- **2D orthographic icon grammar**: schematic icons use flat 2D orthographic geometry (`40x40` viewBox, consistent stroke weights, optical `ink_bbox` centering via `scifig.compose.icons` or harmonized BioCartoon SVGs). Never mix 3D/isometric clip-art with flat linework.
- **Default final export bundle**:
  - editable `SVG` master (transparent nested panels, sanitized CSS, unique IDs);
  - embedded-TrueType `PDF` vector master (`cairosvg` / `scifig export-svg` / `cairo_pdf` / Matplotlib `pdf.fonttype: 42`);
  - exact-`pHYs` `PNG` review image at `300 dpi` (`600 dpi` when dense panels or verified journal rules require it).

Vector output always requires final-size PNG visual inspection plus `scifig audit --editorial --check-parity --strict`.
