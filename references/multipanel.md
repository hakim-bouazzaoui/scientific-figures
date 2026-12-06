# Multi-panel evidence architecture & Swiss-grid composition

This reference combines evidence-driven figure architecture with two complementary production compositors: **Pure-Vector SVG Plate Composition (`scifig compose` / `svg-compose`)** for heterogeneous R/Python/vector masters and **Fignimble** for Python-native Matplotlib composites.

## 1. One Main Question & Distinct Panel Roles

A main manuscript figure should normally answer **one Results-level scientific question**. Write that question before laying out any grid. Assign every panel a distinct inferential role:

- `setup` — cohort, experimental design, or study context (`consort-r`, `ggalluvial-r`, `drawio-vector`);
- `representative` — example image, locus, trajectory, or case (`plotgardener-r`, microscopy);
- `primary` — decisive quantitative evidence (`ggsurvfit-r`, `ggdist`, `scifig.plots`, `ComplexHeatmap`);
- `control` — baseline, negative/positive, or calibration control (`probably`, `dabestr`);
- `decomposition` — explains where the effect arises (`shapviz-r`, `marginaleffects`, `enrichment-dotplot`);
- `stratification` — subgroup or conditional structure (`forestploter-r`, `ggalluvial-r`);
- `validation` — orthogonal or external-cohort evidence (`dcurves`, `pROC`);
- `stress` / `boundary` — perturbation, sensitivity, or failure mode;
- `mechanism` / `summary` — supported mechanistic context or synthesis (`ggdag`, `gt-table-r`).

If two panels play the same inferential role and one can be dropped without weakening the argument, merge them or move one to supplementary material.

### Evidence progression
```text
setup -> decisive comparison -> distribution/residual -> decomposition -> boundary
```
or
```text
cohort stratification -> biomarker uncertainty -> primary endpoint -> subgroup validation
```

---

## 2. Space Allocation & Swiss Outer-Grid Alignment

- **Hierarchy over false symmetry**: panels do not need equal area. Give primary quantitative evidence larger physical width/height than compact setup schematics or narrow controls. Comparable panels should share matched plot-area sizes and axis scales.
- **Swiss outer-grid alignment**:
  - Align left and right outer plate boundaries (`margin_mm`) across rows so stacked or gridded panels snap to clean vertical rails.
  - Separate panels exclusively with calibrated whitespace gutters (`gap_mm`, typically `4–8 mm`). **Never insert horizontal or vertical slate divider lines** (`decorative_divider_line`) and **never wrap heterogeneous panels inside uniform rounded stroked cards** (`uniform_rounded_cards`).
  - Keep nested panel backgrounds **transparent** (`bg = "transparent"` in R `svglite`, `transparent=True` in Matplotlib) over a single clean plate background (`#FFFFFF`) so overlapping margin whitespace never creates opaque white rectangles (`nested_svg_opaque_bg_rect`).
- **Standalone bold panel letters**:
  - Use bold, upright standalone panel letters (`a`, `b`, `c` by default for manuscripts, or `A`, `B`, `C` when venue rules require uppercase) aligned to consistent outer physical offsets (`dx_pt`, `dy_pt`).
  - **Never attach inline banner titles** (`A. Cohort Flow`, `Panel b) Survival` — `panel_letter_with_title`). Let axis titles, direct annotations, and the figure caption carry descriptive prose.
  - **Always paint root panel letters last** in SVG/PDF drawing order so no nested `<svg>` or opaque fill can occlude a letter (`panel_letter_occluded`).
- **Shared semantics**: share legends/colorbars only when scales match, and never silently change a frozen `paper-palette.yaml` category hue across panels.

---

## 3. Choosing the Right Composition Backend

| Scenario | Recommended Composer | Why |
|---|---|---|
| **Mixed R `svglite` + Matplotlib + editable SVG panels / 2D icons** | **Pure-Vector SVG Plate (`scifig compose` / `svg-compose`)** | Sanitizes R `svglite` & external SVG CSS (`light-dark()`/`var(--)`), namespaces SVG IDs, snaps 2D icons to exact anchors, exports standalone modules, enforces 96-DPI px / 72-DPI pt parity, and runs `--editorial-qc --check-parity`. |
| **Python-native Matplotlib `Axes` + external PDF/SVG/Bioicons** | **Fignimble (`fignimble`)** | Composes live Matplotlib `def draw(fig):` panels and imported PDF/SVG assets at exact mm coordinates with native journal presets (`docs/FIGNIMBLE_INTEGRATION.md`). |
| **R-only homogeneous `ggplot2` grid** | **R `patchwork` / `cowplot` / `aplot`** | Spine-aligns axes and collects guides natively inside one R script (`theme_scifig()` + `svglite`), ready for direct export or embedding into a larger plate. |

---

## 4. Pure-Vector SVG Plate Composition (`scifig.compose`)

Define plates declaratively in `compose.yaml` (`schemas/compose-spec.schema.json`) and build with:

```bash
scifig compose build compose.yaml \
  --out-dir results/fig1 \
  --strict-qc --editorial-qc --check-parity
```

Key guarantees built into `CompositeCanvas` (`src/scifig/compose/`):
1. **Backend-specific SVG DOM sanitization (`svg_dom.py` & `adapters.py`)**:
   - `RSvgLitePanelAdapter`: normalizes single-quoted attrs, strips full-canvas opaque `<rect>`, adds `fill: none` to `<polyline>`, scopes `.svglite` CSS rules to the panel wrapper, and namespaces all `id`/`clip-path`/`url(#...)` references so merged R panels never corrupt each other.
   - `MatplotlibPanelAdapter` & `RawSvgPanelAdapter`: strip opaque root fills, resolve non-portable CSS (`light-dark()` / `var(--)`), and namespace IDs cleanly (with optional specialized `NfMetroPanelAdapter` when embedding Mermaid workflow SVGs).
2. **Coordinate parity & standalone constitutive modules**:
   - Converts physical `mm` <-> `pt` (`72/25.4`) <-> SVG user `px` (`96/25.4`) cleanly so `SVG`, `PDF` (`cairosvg` -> `rsvg-convert` -> `pymupdf`), and `PNG` (`resvg_py` -> `rsvg-convert` -> `cairosvg` + `pHYs` DPI) match within `<= 0.5 mm`.
   - Exports each panel independently (`export_modules: true`) as standalone SVG/PDF/PNG modules alongside the composite plate for talks, graphical abstracts, or supplementary reuse.
3. **Anchor-snapped 2D orthographic icon overlays (`anchors.py` & `icons.py`)**:
   - Attach built-in `40x40` 2D orthographic icons (`brain_cns`, `ffpe_cassette_2d`, `dna_tube`, `acgh_slide`, `sequencer`, `who_report`, `biologist_review`, `neural_net`, `flask_assay`, etc.) or provenance-registered BioCartoon/Bioicons SVGs (`load_registered_asset_icon`) using `slot_manifest`, `text_edge` (`textLength` + `TTFMetrics`), or `station_snap`, centered optically by `ink_bbox`.

---

## 5. Geometry Alignment QC (`<= 1.5 pt` Default)

After final layout draw, emit a physical-point geometry manifest:
- Matplotlib: `write_geometry_manifest()`
- Pure-Vector SVG Compose: `CompositeCanvas.geometry_manifest()`

Both feed `audit_alignment_manifest()` (`scifig audit --geometry geometry.json`):
- Default internal QC gate for comparable shared edges, widths/heights, repeated gutters, and panel-label rails: **`<= 1.5 pt`** (internal project threshold, not a universal journal rule).
- Asymmetric hero panels, insets, colorbars, and split KM + risk tables can declare explicit alignment exemptions with a reason (or `align_axes=False` in Fignimble) rather than inflating the global tolerance.

---

## 6. Final Multi-Panel Review Checklist

Inspect both the complete rendered 300-DPI PNG and every individual panel at final physical size:
- standalone bold panel letters painted last, zero banner titles, zero occlusion;
- Swiss outer-grid alignment (`<= 1.5 pt`), whitespace gutters only (zero divider lines or rounded card mosaics);
- disciplined 2-hue + neutral ink hierarchy with consistent frozen category hues across panels;
- zero text collisions, clipping, em-dashes/ASCII arrows, placeholders, or watermarks;
- explicit uncertainty definitions, denominators, and mandatory explicit p-values in survival/oncology;
- clean `scifig audit fig.svg fig.pdf fig.png --editorial --check-parity --strict` and locked `scifig manifest` + `repro-check`.
