# AGENTS.md

Permanent instructions for any coding agent or LLM working in this repository.

## 1. Priorities

Use this order when decisions conflict:

1. scientific truth and fidelity to the supplied data;
2. reproducibility and provenance;
3. interpretability at the final display size;
4. statistical and visual honesty;
5. target-journal or target-medium requirements;
6. visual quality;
7. implementation convenience.

Never improve appearance by changing scientific meaning.

## 2. Start from the scientific purpose

Before final rendering, establish a Figure Contract or an equivalent explicit specification containing at least:

- the main claim or communication goal;
- the Results-level question when the figure is for a manuscript;
- target medium (`manuscript`, `slides`, `poster`, `web`);
- data sources and transformations;
- panel roles for multi-panel figures;
- selected renderer(s);
- output formats.

For a small single-panel request, this contract may remain concise. Do not force unnecessary ceremony.

## 3. Data integrity

- Do not fabricate data, uncertainty, sample sizes, significance, labels, biological mechanisms, or clinical outcomes.
- Do not silently exclude rows, patients, samples, genes, variants, models, or time points.
- Record nontrivial filters, aggregation, normalization, imputation, smoothing, and thresholding.
- When a plot uses an analysis package such as `maftools`, record the function and important analysis parameters, not only the final graphic.
- Prefer deterministic sorting and explicit random seeds where randomness is used.

## 4. Visual system

Read `references/house-style.md` for the default quantitative style and `references/visual-foundations.md` for typography/color/layout principles.

The house style is inspired by visual conventions observed in `ChenLiu-1996/figures4papers`, but this repository must not copy upstream source code or documentation. Reimplement behavior independently and keep attribution in `docs/REFERENCE_SOURCES.md`.

A target journal or an explicit user style can override the house defaults. Such overrides must be recorded; do not silently mix profiles.

## 5. Multi-panel figures

Read `references/multipanel.md`.

- A main manuscript figure should normally answer one Results-level scientific question.
- Panels need distinct inferential roles; do not assemble dashboards of redundant metrics.
- Give more space to the scientifically important panel when appropriate.
- Comparable panels should use comparable axes, scales, legends, color semantics, and plot-area geometry unless the difference is intentional.
- Use physical-point placement for panel labels when possible.

## 6. Renderer routing

Read `assets/render_registry.json` and `references/domain-renderers.md`.

Use the most suitable scientific renderer instead of forcing everything through Matplotlib.

Examples:

- general quantitative/statistical plots -> Matplotlib;
- complex annotated heatmaps / oncoprints -> ComplexHeatmap;
- MAF-centric cancer genomics -> maftools;
- complex set intersections -> ComplexUpset;
- advanced table-integrated forest plots -> forestplot;
- genomic locus/browser tracks -> pyGenomeTracks;
- circular/chord/genome/phylogeny -> pyCirclize;
- editable mechanism/workflow schematics -> Draw.io-compatible vector workflow;
- molecular/cellular 3D and animation -> external `viz-bio-cell-mol` workflow.

Do not install external packages silently. Report missing dependencies and preserve a reproducible command/environment plan.

### Optional scientific presentations

Manimble is an external macOS/Manim Slides editor, not a general-purpose statistical plotting backend. Prefer it when animation or a Python-based editable deck materially improves scientific communication. `scifig render` only plans a deck handoff or converts an already-packaged `.manimble` via the optional `manimbler` CLI. Never claim that a PowerPoint export preserves native animations or fully editable plots. Review every build and retain its original Python deck.

Consult `docs/EXTERNAL_RESOURCES_MANIMBLE_BIOCARTOON.md` for routing, export limitations, and provenance.

### Biological illustration: asset-first policy

For scientific figures, graphical abstracts, slides and teaching materials that need biological/biomedical **illustrations or pictograms**, **search BioCartoon first** (its curated catalogue also indexes Bioicons, NIH BioArt, SciDraw, Reactome, Health Icons and Servier). Prefer an already available, high-quality, scientifically accurate asset over drawing or AI-generating the same standard object from scratch. This is a **conditional preference**, not a mandatory dependency or a universal renderer choice: it does not replace data-driven plots, domain-specific diagrams, actual molecular structures or user-specified custom artwork.

Before selecting an icon: inspect actual candidate artwork rather than trusting text similarity; verify biological identity, style, SVG/PNG availability, editability, attribution and license for the intended use. When an individual asset does not express the intended claim, combine **selected BioCartoon icons** with **newly authored vector geometry, annotation, data plots, or a limited original/generated illustration**. Both techniques may be mixed within one figure, with explicit asset provenance, modifications and human scientific/visual review. Prefer editable SVG originals where available, and avoid unnecessary generated approximations of well-drawn biological assets.

For presentations, Manimble can arrange and animate verified BioCartoon icons alongside original Manim shapes and quantitative plots; its native BioCartoon integration makes this combination practical. Use motion only where it improves understanding. When building or rendering a Manimble + BioCartoon presentation headlessly on macOS Apple Silicon, curating icons via visual contact sheets, sharding slide modules across parallel subagents (2 to 3 slides maximum per worker), or enforcing hard anti-LLM/anti-slop slide gates, follow [`docs/MANIMBLE_HEADLESS_AND_SWARM_PLAYBOOK.md`](docs/MANIMBLE_HEADLESS_AND_SWARM_PLAYBOOK.md). If BioCartoon is unavailable or unsuitable, continue with existing renderers/tools and document the choice. This recommendation is **soft**: scientific fidelity, target-journal rules and licensing take precedence.

## 7. Assets and licenses

Read `docs/LICENSES_AND_ASSETS.md` before importing third-party visual assets.

Bioicons must be handled per icon: preserve author, license, source, and modification information. Never assume all Bioicons assets inherit the MIT license of the Bioicons website code.

GPL tools such as pyGenomeTracks and forestplot are external dependencies; do not copy their source into this repository.

For **agent-independent BioCartoon discovery**, the upstream command `biocartoon search "term" --icons --no-sql --json` is the authoritative catalog search; `scifig assets biocartoon-search` searches only the local manifest. Inspect candidates, then use `scifig assets biocartoon-acquire ID --used-in FIGURE` to explicitly run `get` + format-correct `fetch` and record attribution/hashes (or do those stages separately). No dependency installation or downloads without an explicit command. `biocartoon mcp` is an optional stdio alternative for compatible agents. Manimble's BioCartoon picker already calls the same external CLI; the editor-specific `biocartoon app` subcommand belongs only to the graphical editor build. Do not conflate `manimbler` package conversion with authoring the Python slides.

## 8. Exports

For manuscript figures, prefer editable/vector masters (`PDF`, `SVG`) plus a review raster. Use raster-only output when the scientific data are inherently raster/image-based or the target requires it.

Keep SVG text editable when practical. Export DPI does not replace correct physical dimensions and font sizes.

## 9. QC levels

Use three levels:

- `draft`: code/data sanity, successful rendering, non-empty outputs;
- `review`: draft checks plus rendered text/layout/contrast/panel geometry checks and visual inspection;
- `final`: review checks plus frozen provenance, hashes, target requirements, asset licenses, reproducibility lock, and final-size inspection.

Automated QC never replaces scientific review.

## 10. LLM neutrality

Do not put canonical project state under `.codex/`, `.claude/`, or another provider directory. Canonical state belongs under `.scifig/`. Provider-specific installation instructions may point to the same `skills/scientific-figures/` directory.

## Editorial figures: art direction and reference use

For a **review schematic, mechanism, workflow, cycle or graphical abstract**, read [the editorial illustration guide](references/editorial-illustration.md), use the [visual critique rubric](references/visual-critique-rubric.md) and consult the [curated Nature/Cell Press reference atlas](docs/EDITORIAL_REFERENCE_ATLAS.md) when visual references matter. The ready-to-use brief is [prompts/editorial-figure-director.md](prompts/editorial-figure-director.md). Keep the visual design original and scientifically source-grounded; never trace/recreate copyright-protected journal figures.

Editorial quality requires decisions about **visual grammar, scientific reading order, hierarchy, meaningful whitespace, and asset coherence** before drawing. Reject decorative diagrams that would communicate better as a table. A circular diagram requires actual recurrence/feedback, not an aesthetic preference alone. Perform at least one real rendered visual critique and make repairs before calling a final deliverable finished.

When BioCartoon is useful, search the upstream catalogue, inspect candidate artwork and rights, acquire only selected assets, and combine them with original editable vector/scientific renderers. Do not force icons into unsuitable roles. The palette, font, and visual rules are defaults, not an immutable Nature/Cell impersonation; venue-specific requirements and AI-art policies must be checked for the actual journal and article type.


## Fignimble: preferred multipanel composer

Use [Fignimble](https://pachterlab.github.io/Fignimble/) first for manuscript multipanel and mixed-media composition; preserve Matplotlib, R/Bioconductor, SVG/Draw.io, BioCartoon and genomic renderers as panel producers. Simple plots and specialized stand-alone figures retain their existing routes. The dependency is optional. Read [Fignimble workflow](docs/FIGNIMBLE_INTEGRATION.md) before authoring, adapting or exporting. Use a verified journal profile rather than assuming an upstream preset is a current mandate. Never overwrite existing scientific sources or silently relabel manuscript references.

## Biomedical statistics and experimental plotting

Read [biomedical-stats.md](references/biomedical-stats.md) for the biostatistical workflow, integrity invariants, and plotting conventions.

- Keep statistical analysis decoupled from rendering: run `scifig stats ...` (discover methods via `scifig stats list-methods`) or import validated external Python/R results (`lme4`/`glmmTMB`/`DESeq2`/`edgeR`/`limma`) into schema-validated `stats.json` (`schemas/stats-result.schema.json`).
- Optional statistical dependencies (`[stats]` for `scipy`/`statsmodels`, `[survival]` for `lifelines`) remain modular, lazy-loaded, and never silently installed. Mixed models (LMM/GLMM) are imported via `stats.json` rather than wrapped in `statsmodels.MixedLM`.
- Follow the seven statistical integrity invariants: distinguish biological vs technical replicates (SuperPlot grand summary strictly at biological level), label every error bar explicitly (`SD`, `SEM`, `IQR`, `CI95`), never auto-select tests via a normality gate, preserve sample sizes/effect sizes/CIs/raw & adjusted p-values, generate significance brackets (`add_stat_brackets`) strictly from real statistical results, distinguish `NA` from zero/negative in genomics with explicit `padj == 0` capping, and rasterize dense GWAS clouds (`> 5000` points) while keeping axes/text vector.
- Annotation convention (Nature/NEJM): use explicit p-values (`style="explicit_p"`) by default; **explicit p-values are mandatory in `survival` and `oncology` contexts** (star-only notation is forbidden); star notation is opt-in for experimental biology (`domain_context="experimental"`).
- Optional `style.domain_profile: "biomedical"` applies clean-room biomedical visual conventions without locking palette, physical dimensions, or target-journal typography. Keep strict clean-room boundaries against `prism-plot`, `ggprism` (GPL-3.0), `ggpubr` (GPL-2.0), `tidyplots`, and `statannotations`.

