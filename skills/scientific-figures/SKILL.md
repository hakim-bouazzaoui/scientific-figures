---
name: scientific-figures
description: >-
  Plan, create, revise, audit, and export scientific figures for manuscripts,
  presentations, posters, and reports. Route each task to the appropriate
  quantitative, genomic, biomedical, vector, or 3D renderer while preserving
  the project style, scientific provenance, and final-size quality controls.
---

# Scientific Figures

This skill is platform-neutral. ChatGPT, Codex, Claude Code, Cursor, or another capable agent should operate on the same Figure Contracts, paper palette, manifests, audit artifacts, figure-set manifests, and derivative specifications.

## Core rule

A figure is a scientific communication artifact, not decoration. Preserve the supplied evidence and make the visual encoding serve the claim.

## Operational procedure

1. Read the task, data, scientific context, and target medium.
2. Create or update a Figure Contract. Prefer `scifig plan` for a new nontrivial figure and always run `scifig validate` before final rendering.
3. Resolve the renderer with `scifig route`; `--contract ... --write-back` records the decision. Routing never authorizes silent dependency installation.
4. Read only the references needed for the task:
   - quantitative house style -> `references/house-style.md`
   - typography/color/layout/transforms -> `references/visual-foundations.md`
   - multi-panel manuscript figure -> `references/multipanel.md`
   - domain/specialized renderer -> `references/domain-renderers.md`
   - third-party assets -> `docs/LICENSES_AND_ASSETS.md`
   - reusable templates -> `docs/TEMPLATES.md`
   - cross-figure/presentation orchestration -> `docs/ORCHESTRATION.md`
5. Apply style precedence: scientific constraint -> current paper-palette snapshot when one is intentionally bound -> verified venue -> medium -> domain -> house -> documented exception.
6. If a paper palette is used, treat `freeze` as a reproducible snapshot rather than permanent immutability. It may remain draft while iterating; before a reproducible final figure, snapshot it, bind its id/hash to affected contracts, and run the cross-figure audit. To evolve it later, thaw, edit, and snapshot again.
7. Prefer a reusable template when it accurately matches the scientific object. Use `scifig template list --human`, `scifig template show <id> --human`, and `scifig template init ... --stats stats.json --col CANONICAL=COLUMN --execute --preview` rather than forcing column renames or editing YAML by hand. Do not force data into a template whose semantics do not fit.
8. Render the same scientific specification separately for manuscript/slides/poster/web; do not raster-resize one medium into another. Use `scifig derive` for medium-specific contract/render-spec derivatives.
9. For PowerPoint delivery, prefer the derivative SVG plus transparent PNG fallback from `scifig derive ... --purpose slides --powerpoint`. Treat an optional `.pptx` composition as a presentation artifact, not as the source of truth.
10. For Matplotlib multi-panel figures, write a geometry manifest after final layout and declare comparable-panel alignment groups plus any intentional exemptions.
11. Run `scifig audit` and `scifig preview` at review/final stage (`scifig audit <figure_dir> --strict` auto-discovers sibling outputs, `contract.yaml`, and `stats.json`; `scifig preview <target> --ansi --no-open` generates `preview.png`, an offline HTML5 inspector `preview.html`, PDF collision overlays when needed, and optional 24-bit ANSI terminal art). The core checks rasters (including physical PNG `pHYs` DPI via `--min-dpi`), PDFs (text/fonts/replacement glyphs, physical `width_mm`/`height_mm`, `min_font_pt`/`max_font_pt`, and text collisions), `.svg` masters, optional `--journal-profile <profile.json>` compliance, physical alignment, palette contrast/perceptual separation, and contract accessibility declarations. Visual deviations are warnings by default; `--strict` makes any warning or error a blocking exit code `2` gate. When converting an SVG master to submission files, use `scifig export-svg <svg> --pdf <pdf> [--png <png> --dpi 600]` for true embedded Arial vector PDFs (avoiding MuPDF Helvetica substitution) and exact PNG `pHYs` DPI chunks. On macOS Apple Silicon with `cairosvg`, set `export DYLD_FALLBACK_LIBRARY_PATH=/opt/homebrew/lib`.
12. When several figures belong to the same paper/presentation, create a `scifig set` manifest and audit cross-figure typography/palette consistency. Treat those consistency findings as advisory unless scientific/reproducibility integrity is affected. Optionally export deterministic, tool-agnostic SHA-256 figure provenance for external Electronic Lab Notebooks or reproducibility ledgers with `scifig set eln-export .scifig/figure-set.json --root . --out .scifig/eln-figure-provenance.json` (never required by core commands).
13. At final stage, create a `scifig manifest`, run `scifig repro-check`, then package only a non-drifted figure.
14. Caption/alt-text generation is scaffolding only. Never infer or invent statistics, sample sizes, exclusions, or effects that are not present in the verified analysis/contract.
15. Never mark a journal profile `verified` unless current official/user-provided guidance, source(s), access date, and explicit requirements are recorded.

See `docs/CLI.md`, `docs/QC.md`, and `docs/ORCHESTRATION.md` for command details and gate limitations (`scifig help [command]` prints full usage and examples).


## Editorial figure direction

For conceptual, mechanism, process, cycle, review, graphical-abstract or editorial-quality figure requests, consult `references/editorial-illustration.md` **before laying out the figure**, then apply `references/visual-critique-rubric.md` to the **rendered** result. Use `docs/EDITORIAL_REFERENCE_ATLAS.md` for curated journal-editor guidance, peer-reviewed training and annotated figure links. `prompts/editorial-figure-director.md` is a task-ready prompt with domain examples.

A technical or visually clean plot is not automatically an effective editorial figure. Choose a layout that represents the science (spatial mechanism, conditional loop, time, comparison, decision, data evidence), remove redundant text/decorative icons, and make biological visual assets stylistically coherent. A circular layout requires actual recurrence. Avoid fixed stylistic prescriptions or brittle beauty tests. Editorial review is advisory except where a problem violates scientific truth, publication policy or usable output.

Do **not** treat a Nature Reviews commissioned-figure guide, a Nature research production spec, a historical Cell Press journal example and a current venue's submission requirements as equivalent. Verify journal and AI-art policies before final submission, with current official sources and date of access. Example figures may be studied for transferable principles but not copied or traced.


## Renderer policy

Do not force all figures through one backend.

- Matplotlib: default quantitative and mixed panels.
- pyCirclize: circular/chord/genome/phylogeny.
- pyGenomeTracks: locus and genome-browser tracks.
- ComplexHeatmap: complex annotated heatmaps and oncoprints.
- maftools: MAF-centric cancer genomics and associated analyses.
- ComplexUpset: complex set intersections.
- R forestplot: advanced table-integrated forest plots.
- Draw.io-compatible vector workflow: editable mechanism/workflow/architecture sources.
- `viz-bio-cell-mol`: specialized molecular/cellular 3D and animation.

The registry is packaged with the Python project and mirrored at `assets/render_registry.json` for human inspection. Missing external dependencies are reported, not silently installed.

## Optional external presentation and icon resources

- Manimble: use the `manimble` route for animated scientific presentations and a reproducible handoff to the macOS Python/Manim Slides editor; the optional `manimbler` CLI converts existing `.manimble` packages to MP4/PDF/HTML, **not** PowerPoint.
- BioCartoon: an **asset provider**, not a plotting renderer. Select science-appropriate icons through its separate CLI/MCP or editor; inspect each candidate; save `biocartoon get <id> --json` and the selected SVG/PNG; register its per-asset attribution/license/source/hash using `scifig assets biocartoon-register`.
- Never install external tools silently, claim that all BioCartoon artwork is BSD/CC0, or alter figures' original scientific evidence for a more attractive slide.

For independent agent operation, **call the upstream `biocartoon search ... --icons --no-sql --json`** rather than treating `scifig assets biocartoon-search` (which only reads an already-registered local manifest) as a catalog search. After visual and license review, `scifig assets biocartoon-acquire ID --used-in FIG_ID` explicitly runs upstream `get`/`fetch` and registers the asset. The optional `biocartoon mcp` serves the same catalog over stdio; the desktop editor's own `biocartoon app` command is a **different, editor-only build**. Manimble uses BioCartoon's CLI internally (minimum picker CLI version 0.4.3 at review), not a distinct catalog. Keep third-party tools optional and do not assume ChatGPT or other agents always have terminal access.

Full researched workflow and license distinctions: `docs/EXTERNAL_RESOURCES_MANIMBLE_BIOCARTOON.md`. Headless macOS Apple Silicon setup, visual contact-sheet BioCartoon selection, headless `Scene.render` + editable `.pptx`/`.pdf` export, parallel multi-agent slide sharding (2 to 3 slides max per subagent), and AST/visual anti-slop gates: `docs/MANIMBLE_HEADLESS_AND_SWARM_PLAYBOOK.md`.

### Biological illustration selection: prefer existing assets

When biological icons, cells, organelles, organisms, pathways or laboratory pictograms are required, **first look for a suitable existing BioCartoon asset** before commissioning or generating one from scratch. BioCartoon is a preferred source of illustration assets, **not** a replacement for domain-specific renderers. The selection should be visual and scientific: inspect candidates, check source/author/license/credit, compare variants, and preserve editable SVG when available. If a match exists, reuse or adapt it with recorded provenance. If only part of the composition exists, **combine BioCartoon assets with original vector shapes, data-driven plots, manually drawn or generated elements**; keep the entire figure coherent and scientifically verified.

Do not force an icon into an unsuitable role or generate redundant copies of existing high-quality icons. If no appropriate icon is available, use the best native renderer or create a custom illustration. This is a flexible preference, never a hard quality gate, a licensing shortcut or permission to alter biological meaning. For animated talks, Manimble can combine BioCartoon assets, Manim code and existing figure derivatives. See the integration guide for formats, limitations and provenance.

## Paper palette policy

House palette, paper palette, and numeric colormap are different concepts.

- House palette: default visual language.
- Paper palette: semantic identity of recurring categorical entities across a paper.
- Colormap: numeric-to-color mapping for a quantitative variable.

A paper-palette snapshot is identified by a canonical SHA-256. `frozen` means the current snapshot is reproducible, not that the palette can never evolve. Do not hand-edit a frozen snapshot merely to silence drift; instead `thaw`, make the visual change deliberately, snapshot again, re-bind only affected contracts, and regenerate/audit affected figures.

## Multi-panel policy

A manuscript figure should normally answer one major Results-level question. Panels should contribute different inferential roles rather than repeat metrics. Comparable panels should declare the physical edges that must align. The current 1.5 pt tolerance is an internal QC default, not a journal requirement. Asymmetric hero panels, insets, and special colorbar structures may be exempted only with an explicit reason.

## Integrity gates

Never:

- fabricate values, uncertainty, biological mechanisms, sample sizes, or statistical significance;
- hide exclusions or transformations;
- use a color scale inconsistent with the variable type;
- imply statistical certainty not present in the data;
- change recurring semantic colors across figures without a deliberate palette change;
- claim a journal profile is verified unless current official/user-provided guidance was checked and recorded;
- treat third-party icons as license-free;
- silently update reproducibility hashes after a drift finding;
- treat automated QC as a substitute for final-size visual and scientific review;
- treat a PowerPoint/slide derivative as permission to change scientific content silently.

## Project state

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
  figures/<figure_id>/contract.yaml
  figures/<figure_id>/render.yaml
  figures/<figure_id>/geometry.json
  figures/<figure_id>/manifest.json
  figures/<figure_id>/audit.json
  figures/<figure_id>/text-artifacts.json
```

Derived manuscript/slide/poster/web files may live under a separate `derivatives/` or project-defined output directory, but should retain provenance back to the canonical contract/render spec.

Do not make `.codex/`, `.claude/`, or another provider directory the canonical scientific record.


## Fignimble: preferred multipanel composer

Use [Fignimble](https://pachterlab.github.io/Fignimble/) first for manuscript multipanel and mixed-media composition; preserve Matplotlib, R/Bioconductor, SVG/Draw.io, BioCartoon and genomic renderers as panel producers. Simple plots and specialized stand-alone figures retain their existing routes. The dependency is optional. Read [Fignimble workflow](../../docs/FIGNIMBLE_INTEGRATION.md) before authoring, adapting or exporting. Use a verified journal profile rather than assuming an upstream preset is a current mandate. Never overwrite existing scientific sources or silently relabel manuscript references.

## Biomedical statistics & autonomous `scifig stats` CLI

Consult `references/biomedical-stats.md` and `AGENTS.md` for statistical integrity rules, biomedical plotting conventions, and Fignimble multi-renderer composition (see `examples/showcase/`).

- Run `scifig stats list-methods` to discover all available methods, CLI flags, optional extras (`[stats]`, `[survival]`), and external R LMM/GLMM import guidance (`scifig stats validate <file> --import-external`).
- Execute analyses independently of plotting (`scifig stats describe|compare|categorical|correlate|regress|dose-response|survival|agreement ... --out stats.json`) and pass the validated `stats.json` into `scifig.plots` primitives, `add_stat_brackets`, `scifig audit --contract ... --stats stats.json`, and `scifig manifest ... --stats stats.json`.
- All `scifig.plots` primitives (`column-scatter`, `summary-errorbar`, `bar-points`, `grouped-scatter`, `superplot`, `estimation-plot`, `xy-kinetics`, `dose-response`, `kaplan-meier`, `forest-simple`, `bland-altman`, `waterfall`, `swimmer`, `spider-trajectory`, `proportions-ci`, `volcano`, `ma-plot`, `manhattan`, `qq-plot`, `pca-variance`, `mutational-spectrum`, `enrichment-dotplot`) are `Axes`/Fignimble-safe and never call `plt.figure()`.
- Apply `style.domain_profile: "biomedical"` optionally without overriding verified journal typography, paper palettes, or physical canvas dimensions.
- Enforce Nature/NEJM p-value formatting: explicit p-values by default, **mandatory explicit p-values in survival and oncology**, and opt-in stars only for experimental biology.

