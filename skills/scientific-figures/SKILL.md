---
name: scientific-figures
description: >-
  Plan, create, revise, audit, and export scientific figures for manuscripts,
  presentations, posters, and reports. Route each task across R (101 curated
  CRAN/Bioconductor libraries), Python Matplotlib, Pure-Vector SVG Composition,
  Fignimble, Draw.io, or 3D renderers while preserving shared design tokens,
  scientific provenance, anti-LLM-tic editorial standards, and final-size QC.
---

# Scientific Figures

This skill is platform-neutral. ChatGPT, Codex, Claude Code, Cursor, or another capable agent should operate on the same Figure Contracts, StyleTokens, paper palette, manifests, audit artifacts, figure-set manifests, and derivative specifications.

## Core rule

A figure is a scientific communication artifact, not decoration. Preserve the supplied evidence and make the visual encoding serve the claim.

## Operational procedure

1. Read the task, data, scientific context, and target medium.
2. Create or update a Figure Contract. Prefer `scifig plan` for a new nontrivial figure and always run `scifig validate` before final rendering.
3. Resolve the renderer with `scifig route <figure_type> [--backend auto|r|python]`; `--contract ... --write-back` records the decision. Routing never authorizes silent dependency installation. When targeting R, check availability with `scifig r doctor --human` and inspect packages via `scifig r catalog --human` or `scifig r install-plan`.
4. Read only the references needed for the task:
   - quantitative house style & 2-hue + neutral ink tokens -> `references/house-style.md`
   - typography/color/layout/transforms -> `references/visual-foundations.md`
   - multi-panel manuscript figures (Pure-Vector SVG Plate & Fignimble) -> `references/multipanel.md`
   - domain/specialized R & Python renderers -> `references/domain-renderers.md`
   - editorial design & anti-LLM-tic critique -> `references/editorial-illustration.md`, `references/visual-critique-rubric.md`
   - third-party assets & external license boundaries -> `docs/LICENSES_AND_ASSETS.md`
   - reusable templates -> `docs/TEMPLATES.md`
   - cross-figure/presentation orchestration -> `docs/ORCHESTRATION.md`
5. Apply 7-layer style precedence via `scifig.tokens`: `house` < `domain_profile` < `medium` < `journal_preset` < verified `journal_profile` < frozen `paper_palette` snapshot < explicit figure `exceptions`/`overrides`. Bridge the exact same `StyleTokens` into Matplotlib (`to_matplotlib_rc`) and R (`r/scifig_theme.R` + `tokens.json`).
6. If a paper palette is used, treat `freeze` as a reproducible snapshot rather than permanent immutability. It may remain draft while iterating; before a reproducible final figure, snapshot it, bind its id/hash to affected contracts, and run the cross-figure audit. To evolve it later, thaw, edit, and snapshot again.
7. Prefer a reusable template when it accurately matches the scientific object. Use `scifig template list --human`, `scifig template show <id> --human`, and `scifig template init ... --stats stats.json --col CANONICAL=COLUMN --execute --preview` rather than forcing column renames or editing YAML by hand. Do not force data into a template whose semantics do not fit.
8. Render the same scientific specification separately for manuscript/slides/poster/web; do not raster-resize one medium into another. Use `scifig derive` for medium-specific contract/render-spec derivatives.
9. For PowerPoint delivery, prefer the derivative SVG plus transparent PNG fallback from `scifig derive ... --purpose slides --powerpoint`. Treat an optional `.pptx` composition as a presentation artifact, not as the source of truth.
10. For multi-panel figures, record physical panel geometry (`write_geometry_manifest` in Matplotlib or `CompositeCanvas.geometry_manifest()` in `scifig.compose`) and declare comparable-panel alignment groups plus any intentional exemptions.
11. Run `scifig audit` and `scifig preview` at review/final stage (`scifig audit <figure_dir> --editorial --check-parity --strict` auto-discovers sibling outputs, `contract.yaml`, and `stats.json`; `scifig preview <target> --ansi --no-open` generates `preview.png`, an offline HTML5 inspector `preview.html`, PDF collision overlays when needed, and optional 24-bit ANSI terminal art). The modular `scifig.qc` auditor checks:
    - rasters (physical PNG `pHYs` DPI via `--min-dpi`, blank/transparency screening);
    - PDFs (extractable text, embedded fonts, replacement glyphs, physical `width_mm`/`height_mm`, `min_font_pt`/`max_font_pt`, text collisions, always-on text hygiene);
    - `.svg` masters (valid XML, `viewBox`, dimensions, duplicate IDs, CSS portability against `light-dark()`/`var(--)`/`color-mix()`, opaque nested backgrounds, panel-letter occlusion, unscoped `.svglite` CSS, always-on typography/placeholder/watermark hygiene);
    - opt-in `--editorial` anti-LLM-tic checks (`panel_letter_with_title`, `decorative_divider_line`, `uniform_rounded_cards`);
    - opt-in `--check-parity` cross-format SVG/PDF/PNG dimension, text-recall, and pixel MAE checks;
    - optional `--journal-profile`, physical alignment (`<= 1.5 pt` default), palette contrast/Delta-E separation, accessibility, and statistical integrity contracts.
    Visual deviations are warnings by default; `--strict` makes any warning or error a blocking exit code `2` gate. When converting a standalone SVG master to submission files, use `scifig export-svg <svg> --pdf <pdf> [--png <png> --dpi 600]` (or `scifig compose build compose.yaml --out-dir <DIR> --strict-qc --editorial-qc --check-parity` for multi-backend plates). On macOS Apple Silicon with `cairosvg`, set `export DYLD_FALLBACK_LIBRARY_PATH=/opt/homebrew/lib`.
12. When several figures belong to the same paper/presentation, create a `scifig set` manifest and audit cross-figure typography/palette consistency. Optionally export deterministic, tool-agnostic SHA-256 figure provenance with `scifig set eln-export .scifig/figure-set.json --root . --out .scifig/eln-figure-provenance.json`.
13. At final stage, create a `scifig manifest` (optionally recording R runtime provenance via `scifig r env-snapshot`), run `scifig repro-check`, then package only a non-drifted figure.
14. Caption/alt-text generation is scaffolding only. Never infer or invent statistics, sample sizes, exclusions, or effects that are not present in the verified analysis/contract.
15. Never mark a journal profile `verified` unless current official/user-provided guidance, source(s), access date, and explicit requirements are recorded.

See `docs/CLI.md`, `docs/QC.md`, and `docs/ORCHESTRATION.md` for command details and gate limitations (`scifig help [command]` prints full usage and examples).

## Renderer Routing Decision Tree

Do not force all figures through one backend. Choose the best scientific engine first:

1. **R first (external `Rscript` + `scifig_theme.R`, `--backend r` or dedicated R route)** when R's grammar of graphics, typography, precision, or domain libraries are superior:
   - `ggplot2-r`: publication distributions/uncertainty (`ggdist` rainclouds/slabs, `ggridges`, `dabestr`, `bayesplot`, `marginaleffects`, `tidyplots`), math/physics/spatial (`metR` contours/streamlines, `ggdensity` 2D HDRs, `ggtern`, `sf`, `latex2exp`), ML/XAI (`ggdag`, `probably`, `yardstick`), single-cell/genomics (`ggrastr`/`scattermore`, `dittoSeq`, `EnhancedVolcano`, `ggmanh`, `gggenes`, `ggseqlogo`), and custom publication R scripts (`inputs.script`).
   - `consort-r`: clinical trial CONSORT/STARD flowcharts (`svglite`-open-first font measurement, miter joins).
   - `ggalluvial-r`: mass-conserving cohort stratification alluvial/Sankey flows (with pure-`ggplot2` cubic-Bezier fallback).
   - `ggsurvfit-r`: modern MIT Kaplan-Meier, competing risks (`ggcuminc`), and aligned risk tables with mandatory explicit p-values.
   - `forestploter-r` (MIT; or legacy `forestplot-r`, GPL-2.0): multi-column table-integrated clinical/meta-analysis forest plots.
   - `complexheatmap` / `maftools` / `complexupset` / `plotgardener-r` / `ggtree-r`: multi-omic heatmaps/oncoprints, MAF somatic genomics, `>= 4`-set UpSet matrices, coordinate-exact Hi-C/genomic tracks, and multi-ring phylogenies.
   - `ggraph-r`: biological/regulatory networks, hive/arc diagrams, and computational DAGs.
   - `shapviz-r`: publication SHAP beeswarm/waterfall/force/dependence explainability plots from numeric TSV/CSV matrices.
   - `gt-table-r`: Table 1 clinical demographics, multivariable regression summaries, and inline sparklines (`gt` + `gtsummary` + `gtExtras`).
2. **Matplotlib (`scifig.plots`, `--backend python`)** for zero-R CLI templates, native Fignimble `Axes`/`SubplotSpec` panels, microscopy/image overlays, `pyCirclize` circular canvases, and pure-Python reproducible pipelines.
3. **Specialized Python / Vector / CLI / 3D / Talk routes**:
   - `pycirclize`: circular genomes, chords, circular phylogenies.
   - `pygenometracks`: external GPL-3.0 BigWig/BED/Hi-C track browser CLI.
   - `drawio-vector`: manually editable mechanism/workflow/architecture `.drawio` XML + SVG preview.
   - `nf-metro`: optional external CLI adapter for multi-track Mermaid workflow metro maps.
   - `viz-bio-cell-mol`: molecular/cellular 3D and physical simulations.
   - `manimble`: animated Python / Manim Slides scientific talks.

The registries are packaged with the Python wheel and mirrored at `assets/render_registry.json` and `assets/r_packages_registry.json` (101 verified R packages across 9 domains). Missing external dependencies are reported, never silently installed, and `rpy2` is never used.

## Multi-Panel Composition: Pure-Vector SVG Plate vs Fignimble

Choose the composition layer that matches your panel producers:

- **Pure-Vector SVG Plate (`scifig compose` / `svg-compose`)**: use when assembling heterogeneous vector SVGs produced by **R `svglite`**, **Matplotlib**, and **vector schematics or 2D orthographic icons**. `CompositeCanvas` normalizes `svglite` quotes/polylines/opaque background rects/scoped `.svglite` CSS, sanitizes non-portable CSS (`light-dark()`/`var(--)`) and tool watermarks from external SVGs, namespaces all SVG IDs, snaps icons onto exact anchors (`slot_manifest`, `text_edge`, `station_snap`), maintains 96-DPI px / 72-DPI pt parity, exports standalone constitutive modules, and emits `geometry_manifest()` for `1.5 pt` alignment QC.
- **Fignimble (`fignimble`)**: use first for manuscript composites built primarily from native Python/Matplotlib `Axes` panels combined with external PDF/SVG/Bioicons assets at exact mm coordinates. Read `docs/FIGNIMBLE_INTEGRATION.md` before authoring, adapting, or exporting.
- **Hybrid workflow**: produce native R `svglite` panels (`consort-r`, `ggalluvial-r`, `ggsurvfit-r`, `ggplot2-r`) and Python/Matplotlib panels cleanly as transparent SVGs, compose them into a Swiss-grid vector plate via `scifig compose build` (or import finalized PDFs/SVGs into Fignimble), and audit the assembled SVG + PDF + PNG together with `--editorial --check-parity --strict`.

## Editorial Figure Direction & Anti-LLM-Tic Discipline

For conceptual, mechanism, process, cycle, review, graphical-abstract, or multi-panel editorial figures, consult `references/editorial-illustration.md` **before laying out the figure**, then apply `references/visual-critique-rubric.md` to the **rendered** result. Use `docs/EDITORIAL_REFERENCE_ATLAS.md` for curated journal-editor guidance and `prompts/editorial-figure-director.md` for task-ready direction (including Example Brief D for multi-discipline R + Python scientific plates).

Enforce these hard anti-LLM-tic rules before delivery:

- **Standalone bold panel letters only**: place clean bold `a`, `b`, `c` (or `A`, `B`, `C`) at the root layer above all nested `<svg>` frames; never attach inline panel banner titles (`panel_letter_with_title`) or let a nested box occlude a letter (`panel_letter_occluded`).
- **Whitespace over crutches**: never insert full-canvas muted divider rules (`decorative_divider_line`) or uniform light-filled stroked rounded card mosaics (`uniform_rounded_cards`).
- **2-hue + neutral ink hierarchy**: use the neutral slate ink scale plus at most 2 semantic accent hues unless the science requires more distinct categories or a perceptual colormap (`scico`/`viridisLite`).
- **Clean scientific typography**: zero em-dashes (`—`), space-padded ` · ` / ` | ` / ` -- `, ASCII arrows (`->`, `=>`), placeholders (`TBD`, `TODO`), or external tool watermarks (`tool_watermark`).
- **2D orthographic icon grammar**: when schematics need icons, maintain a single flat 2D orthographic thin-line visual language with uniform stroke weight and optical `ink_bbox` centering (`scifig.compose.icons` built-in 40x40 icons or palette/stroke-harmonized BioCartoon/Bioicons SVGs). Never mix 3D/isometric clip-art with flat linework.
- **Circular layouts require true recurrence**: never bend a linear clinical or experimental workflow into a circle.

Do **not** treat a Nature Reviews commissioned-figure guide, a Nature research production spec, a historical Cell Press journal example, and a current venue's submission requirements as equivalent. Verify journal and AI-art policies before final submission, with current official sources and date of access.

## Optional External Presentation and Icon Resources

- **Manimble**: use the `manimble` route for animated scientific presentations and reproducible handoff to the macOS Python/Manim Slides editor; the optional `manimbler` CLI converts existing `.manimble` packages to MP4/PDF/HTML, **not** PowerPoint.
- **BioCartoon**: an **asset provider**, not a plotting renderer. Search upstream first (`biocartoon search "term" --icons --no-sql --json`), visually inspect candidates, check per-icon author/license/credit, and acquire/register provenance via `scifig assets biocartoon-acquire ID --used-in FIG_ID` or `scifig assets biocartoon-register`. Never assume all icons are BSD/CC0.
- Full researched workflow: `docs/EXTERNAL_RESOURCES_MANIMBLE_BIOCARTOON.md` and `docs/MANIMBLE_HEADLESS_AND_SWARM_PLAYBOOK.md`.

### Biological illustration selection: prefer existing assets

When biological icons, cells, organelles, organisms, pathways, or lab pictograms are required, **first check existing BioCartoon/Bioicons assets** (or the 12 clean-room 2D orthographic icons in `scifig.compose.icons` for clinical/genomic workflow stations) before drawing or generating from scratch. Visually inspect candidates, match 2D orthographic line weight and palette, preserve editable SVG when available, and register SHA-256 provenance.

## Paper Palette Policy

House palette, paper palette, and numeric colormap are different concepts:

- **House palette**: default visual language (neutral slate ink + disciplined semantic accents).
- **Paper palette**: semantic identity of recurring categorical entities across a paper.
- **Colormap**: perceptually uniform numeric-to-color mapping (`scico`/`viridisLite`) for a quantitative variable.

A paper-palette snapshot is identified by a canonical SHA-256. `frozen` means the current snapshot is reproducible, not immutable forever. To revise colors deliberately, `thaw`, edit, snapshot again, re-bind affected contracts, and regenerate/audit affected figures.

## Multi-Panel Policy

A manuscript figure should normally answer one major Results-level question. Panels should contribute different inferential roles rather than repeat metrics. Comparable panels should declare the physical edges that must align (`<= 1.5 pt` internal QC default; asymmetric hero panels, insets, and colorbars may be exempted with an explicit reason).

## Integrity Gates

Never:

- fabricate values, uncertainty, biological mechanisms, sample sizes, or statistical significance;
- hide exclusions or transformations;
- use a color scale inconsistent with the variable type;
- imply statistical certainty not present in the data;
- change recurring semantic colors across figures without a deliberate palette change;
- claim a journal profile is verified unless current official/user-provided guidance was checked and recorded;
- treat third-party icons as license-free;
- silently install Python, R, or system dependencies (`CR-03`) or import `rpy2` / vendor GPL code (`CR-01`);
- silently update reproducibility hashes after a drift finding;
- treat automated QC as a substitute for final-size visual and scientific review;
- treat a PowerPoint/slide derivative as permission to change scientific content silently.

## Project State

Canonical agent-independent state belongs under `.scifig/`:

```text
.scifig/
  project.yaml
  paper-palette.yaml
  paper-palette.yaml.lock.json
  datasets.json
  figure-set.json
  eln-figure-provenance.json   # optional
  journals/<journal>.json
  assets/{bioicons.json,biocartoon.json}
  figures/<figure_id>/{contract.yaml,render.yaml,geometry.json,manifest.json,audit.json,text-artifacts.json,stats.json}
```

Derived manuscript/slide/poster/web files may live under `derivatives/` or a project-defined output directory while retaining provenance back to the canonical contract/render spec. Never make `.codex/`, `.claude/`, or `.gemini/` the canonical scientific record.

## Biomedical Statistics & Autonomous `scifig stats` CLI

Consult `references/biomedical-stats.md` and `AGENTS.md` for statistical integrity rules, biomedical plotting conventions, and multi-renderer composition (see `examples/showcase/`).

- Run `scifig stats list-methods` to discover all available methods, CLI flags, optional extras (`[stats]`, `[survival]`), and external R LMM/GLMM import guidance (`scifig stats validate <file> --import-external`).
- Execute analyses independently of plotting (`scifig stats describe|compare|categorical|correlate|regress|dose-response|survival|agreement ... --out stats.json`) and pass the validated `stats.json` into `scifig.plots` primitives, R adapters, `add_stat_brackets`, `scifig audit --contract ... --stats stats.json`, and `scifig manifest ... --stats stats.json`.
- All `scifig.plots` primitives (`column-scatter`, `summary-errorbar`, `bar-points`, `grouped-scatter`, `superplot`, `estimation-plot`, `xy-kinetics`, `dose-response`, `kaplan-meier`, `forest-simple`, `bland-altman`, `waterfall`, `swimmer`, `spider-trajectory`, `proportions-ci`, `volcano`, `ma-plot`, `manhattan`, `qq-plot`, `pca-variance`, `mutational-spectrum`, `enrichment-dotplot`) are `Axes`/Fignimble-safe and never call `plt.figure()`.
- Apply `style.domain_profile: "biomedical"` optionally without overriding verified journal typography, paper palettes, or physical canvas dimensions.
- Enforce Nature/NEJM p-value formatting: explicit p-values by default, **mandatory explicit p-values in survival and oncology**, and opt-in stars only for experimental biology.
