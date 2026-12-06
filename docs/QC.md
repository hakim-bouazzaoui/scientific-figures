# Rendered QC contract (`scifig.qc`)

Automated QC is a modular diagnostic and verification layer, never a substitute for scientific or final-size visual review. Missing/corrupt outputs, duplicate SVG IDs, unfinished placeholders, and invalid reproducibility metadata are blocking **errors**; typography, CSS portability, composition hygiene, palette contrast, collisions, alignment, editorial anti-LLM-tic rules, and cross-format parity deviations are **warnings** by default and become blocking exit code `2` gates under `--strict`.

## Modular `src/scifig/qc/` Package Architecture

`scifig.qc` is organized as a focused package with lazy optional imports (`pymupdf`, `PIL`, `numpy` imported strictly inside functions so core SVG/contract/color audits run with zero optional extras):

| Module | Responsibility |
|---|---|
| `scifig.qc.common` | `_finding`, `sha256_file`, `repro_lock`, `audit_repro_lock`, `findings_summary`, `write_audit_report`, shared SVG CSS/transform parsers |
| `scifig.qc.raster` | `audit_raster` — existence, dimensions, transparency, blank/dynamic-range, physical PNG `pHYs` DPI |
| `scifig.qc.pdf` | `audit_pdf` — text extraction, embedded fonts, replacement glyphs, word collisions, QA overlay PDF, text hygiene, optional editorial check |
| `scifig.qc.svg` | `audit_svg` — XML validity, `viewBox`, dimensions, duplicate IDs, CSS portability, nested opaque rects, panel-letter occlusion, `.svglite` CSS scoping, font/size metadata, text hygiene, optional editorial check |
| `scifig.qc.editorial` | Shared always-on text hygiene (`audit_text_hygiene`) + opt-in editorial anti-LLM-tic checks (`audit_svg_editorial`, `audit_pdf_editorial_page`) |
| `scifig.qc.parity` | `audit_format_parity` — cross-format SVG vs PDF vs raster physical dimensions, text token recall, outlined-text detection, and rendered RGB pixel MAE |
| `scifig.qc.journal` | `audit_against_journal_profile` — verified journal width, font family, font size, and raster DPI compliance |
| `scifig.qc.color` | `relative_luminance`, `contrast_ratio`, `delta_e76`, `audit_color_set` |
| `scifig.qc.contracts` | `audit_accessibility_contract`, `audit_statistics_contract` |
| `scifig.qc.dispatch` | `audit_outputs(paths, *, qa_dir=None, min_dpi=None, editorial=False, check_parity=False)` |

All 19 legacy `scifig.qc` symbols plus `audit_svg_editorial` and `audit_format_parity` are re-exported directly from `scifig.qc`.

---

## 1. Raster Sanity (`audit_raster`)

Verifies that PNG/JPG/TIFF outputs exist, are non-empty, exceed tiny dimension thresholds, are not fully transparent or near-blank, carry plausible luminance dynamic range, and satisfy physical `pHYs` / TIFF DPI against `--min-dpi`.

- **Errors**: `missing_or_empty`, `tiny_raster`, `fully_transparent`, `near_blank`
- **Warnings**: `low_dynamic_range`, `low_or_missing_dpi`

---

## 2. PDF Text, Fonts, Glyphs & Collisions (`audit_pdf`)

Inspects page count, physical `width_mm`/`height_mm`, extractable text character count, span `min_font_pt`/`max_font_pt`, embedded TrueType font status, Unicode replacement glyphs (`\ufffd`), text extending beyond the page box, word-level overlaps (optionally writing a marked QA overlay PDF via `--qa-dir`), always-on text hygiene, and opt-in `--editorial` banner checks.

- **Errors**: `missing_or_empty`, `replacement_glyph`, `placeholder_text`
- **Warnings**: `no_extractable_text`, `font_not_embedded`, `text_outside_page`, `text_collision`, `llm_typography_tic`, `tool_watermark`, plus `panel_letter_with_title` when `editorial=True`

---

## 3. SVG XML, Portability & Multi-Backend Composition (`audit_svg`)

Audits standalone and multi-backend composite SVGs (`r-svglite`, `nf-metro`, `matplotlib`, `svg-compose`) with zero optional Python dependencies, reporting physical `width_mm`, `height_mm`, `min_font_pt`, `max_font_pt`, `font_families`, `extractable_text_chars`, and SHA-256:

- **Errors**:
  - `missing_or_empty`, `invalid_svg_xml`, `invalid_svg_root`, `replacement_glyph`
  - `duplicate_svg_ids`: two or more elements share the same `id` (breaks `clipPath`/`url(#...)` across merged SVG panels)
  - `placeholder_text`: unfinished placeholder strings (`TBD`, `TBA`, `TODO`, `FIXME`, `PLACEHOLDER`, `LOREM IPSUM`, `[insert ...]`); explicitly immune to legitimate biology tokens such as `chrX`, `XX`, `XY`
- **Warnings (always-on)**:
  - `missing_viewbox`, `missing_dimensions`, `external_image_href`
  - `svg_unsupported_css`: non-portable CSS functions/media queries that break Cairo, `rsvg-convert`, `resvg`, or Illustrator (`light-dark(`, `var(--`, `color-mix(`, `@media (prefers-color-scheme`)
  - `nested_svg_opaque_bg_rect`: an opaque solid `<rect>` covers `>= 90%` of a nested `<svg>` viewport (occludes sibling panels or canvas elements)
  - `panel_letter_occluded`: a root-layer panel letter (`a`, `b`, `A`, `B`, ...) is painted before an overlapping nested `<svg>` or opaque `<rect>`
  - `unscoped_svglite_css`: `<style>` contains `.svglite` CSS rules without an enclosing `svglite`-classed wrapper
  - `llm_typography_tic`: discouraged LLM punctuation/separators — em-dash (`—`), ASCII arrows (`->`, `=>`, `<-`, `<->`, `-->`, `<--`, `<=>`), and space-padded ` · `, ` | `, ` -- ` (immune to CLI flags like `--only_analysis`, math expressions like `|log2FC|`, and units)
  - `tool_watermark`: external tool watermarks (`Created with nf-metro`, `Made with BioRender`, `Created with BioRender`)

---

## 4. Opt-In Editorial Anti-LLM-Tic Rules (`--editorial` / `editorial=True`)

Enabled explicitly via `scifig audit ... --editorial` (or `audit_svg(..., editorial=True)`, `audit_pdf(..., editorial=True)`, `audit_outputs(..., editorial=True)`, `scifig compose build ... --editorial-qc`) so legacy fixtures remain untouched by default:

- **`panel_letter_with_title`** *(warning, SVG & PDF)*: detects panel letters paired with inline banner titles — either in a single string (`A. Survival Analysis`, `Panel a) Cohort Flow`) or as a standalone panel letter adjacent to a title on the same baseline. Prefer standalone bold panel letters (`a`, `b`, `c`).
- **`decorative_divider_line`** *(warning, SVG)*: detects top-level neutral muted horizontal (`>= 55%` canvas width) or vertical (`>= 30%` canvas height) rule lines used as panel dividers instead of calibrated Swiss whitespace gutters.
- **`uniform_rounded_cards`** *(warning, SVG)*: detects `>= 3` uniform light-filled stroked rounded rectangles (`rx`/`ry > 0`, within `12%` width/height tolerance, excluding legends/badges/stations) forming a generic LLM card mosaic.

---

## 5. Opt-In Cross-Format Parity QC (`--check-parity` / `check_parity=True`)

Enabled via `scifig audit fig.svg fig.pdf fig.png --check-parity` (or `audit_format_parity(paths)` / `scifig compose build ... --check-parity`). Groups sibling SVG, PDF, and raster outputs (comparing directly for single bundles or by `(directory, stem)` in batch runs) and checks:

- **`parity_dimension_mismatch`** *(warning)*: physical `width_mm`/`height_mm` differs across SVG, PDF, or raster beyond `dim_tol_mm` (default `0.5 mm`), or relative aspect ratio differs by `> 2%`.
- **`parity_text_outlined`** *(warning)*: SVG contains extractable text tokens, but sibling PDF has zero extractable text (glyphs were outlined to paths or rasterized).
- **`parity_text_loss`** *(warning)*: PDF text token recall relative to sibling SVG falls below `min_text_recall` (default `0.90`).
- **`parity_visual_divergence`** *(warning)*: PyMuPDF-rendered PDF vs sibling PNG diverges beyond `max_pixel_mae` (default `6.0` RGB units) or `max_diff_pixel_frac` (default `0.03` pixels differing by `> 20` RGB units).

---

## 6. Physical Panel Alignment, Journal Profile, Accessibility & Color

- **Physical alignment (`audit_alignment_manifest`)**: Matplotlib (`write_geometry_manifest()`) and `scifig.compose` (`CompositeCanvas.geometry_manifest()`) record panel rectangles in physical points. Default comparable-panel tolerance is **`<= 1.5 pt`** (internal QC default; intentional asymmetric panels, insets, or colorbars may declare explicit exemptions).
- **Verified journal profile (`audit_against_journal_profile`)**: warns on `journal_width_exceeds_maximum`, `journal_font_too_small`, `journal_disallowed_font`, and `journal_raster_dpi_below_minimum`.
- **Color & accessibility (`audit_color_set`, `audit_accessibility_contract`)**: flags `low_background_contrast`, `low_color_separation` (CIELAB Delta-E; not a CVD simulator), `color_only_encoding`, `invalid_redundant_encodings`, `missing_alt_text` (web), and `invalid_accessibility_contract` (error).

---

## 7. Statistical Integrity (`audit_statistics_contract`)

When `--contract <contract.yaml>` (and optional `--stats <stats.json>`) is supplied to `scifig audit`, `audit_statistics_contract()` checks statistical integrity invariants under `contract_statistics` without blocking legacy contracts declaring `"statistics": {}`:

- **Blocking errors**: `invalid_statistics_contract`, `invalid_stats_file_reference`, `conflicting_stats_file_refs`, `missing_stats_file`, `invalid_stats_file`, `invalid_stats_payload`, `stats_sha256_without_file`, `stats_sha256_drift`, `stars_forbidden_in_clinical_context` (star-only notation rejected in `survival`/`oncology`), and `invalid_or_fabricated_pvalue`.
- **Advisory warnings** (blocking under `--strict`): `missing_stats_sha256`, `missing_error_bar_type`, `normality_gate_used`, `missing_multiple_testing_correction`, `missing_adjusted_pvalues`, `possible_pseudoreplication`, `unmapped_comparison_group`, and `missing_denominator_or_missingness_note`.

---

## 8. Reproducibility & Provenance

Final figures should bind a manifest (`scifig manifest` + `scifig repro-check`) locking:
- Figure Contract hash, frozen paper palette hash (when used), and validated `stats.json` hash;
- raw/derived input hashes, plotting/analysis code hashes, and output hashes;
- renderer identity/version, invocation command, Python/platform versions (`scipy`, `statsmodels`, `lifelines`, etc.), and optional R runtime snapshot (`scifig r env-snapshot` / `capture_environment(include_r=True)`).

Resolve hash drift explicitly rather than silently rewriting locks. To evolve a frozen paper palette deliberately, run `scifig palette thaw`, edit, `freeze`, re-bind affected contracts, and regenerate/audit affected figures.
