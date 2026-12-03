# scientific-figures

`scientific-figures` is a renderer-agnostic, LLM-agnostic toolkit for reproducible scientific figures used in manuscripts, presentations, posters, reports, and web communication.

It separates four concerns that are often mixed together:

1. **scientific intent** — what the figure must establish;
2. **visual system** — typography, color, axes, layout, panel hierarchy, and export conventions;
3. **renderer selection** — Matplotlib, R/Bioconductor, pyGenomeTracks, pyCirclize, Draw.io, Blender, or another specialized backend;
4. **quality control** — rendered geometry, typography, collisions, accessibility, provenance, and reproducibility.

## Design principles

- Scientific correctness is more important than visual polish.
- The default quantitative house style is a clean reimplementation of conventions observed in `ChenLiu-1996/figures4papers`; no upstream code or prose is vendored.
- Multi-panel figures are organized as scientific arguments, not dashboards.
- A paper can snapshot a semantic palette so recurring methods, cohorts, treatments, states, and outcomes stay coherent across figures while remaining explicitly evolvable.
- Manuscript, slide, poster, and web outputs are re-rendered from the same scientific specification rather than raster-resized from one another.
- Specialized scientific software remains specialized; this repository orchestrates it instead of reimplementing it.
- Every external asset and every nontrivial transformation must be traceable.
- Canonical agent/project state is provider-neutral so ChatGPT, Codex, Claude, Cursor, or another capable agent can use the same contracts.


## Editorial-quality conceptual figures

For journal-review schematics, mechanism diagrams, graphical abstracts, workflows, feedback cycles and other editorial figures, the repository adds an **art-direction layer** on top of the existing renderers:

- [Editorial illustration and composition principles](references/editorial-illustration.md) — meaning-first layout, nondecorative biology, and BioCartoon asset-first composition;
- [Nature/Cell Press visual-reference atlas](docs/EDITORIAL_REFERENCE_ATLAS.md) — vetted links with context, example figure analyses and source/license limitations;
- [Visual critique and repair rubric](references/visual-critique-rubric.md) — inspect actual final-size renders, identify defects and rerender;
- [Reusable agent prompt with three example briefs](prompts/editorial-figure-director.md) — conditional cycle, biological pathway and oncology/AI multipanel.

These references help agents make editorial decisions; they **do not** claim endorsement by a publisher, mandate a fixed palette, or replace venue-specific requirements. Source illustrations are linked rather than copied. See [the agent skill](skills/scientific-figures/SKILL.md).


## Architecture

```mermaid
flowchart TD
    Input["Scientific question + raw data + experimental design"]
    Stats["scifig stats or external R (SciPy, statsmodels, lifelines, lme4, DESeq2)"]
    StatsJSON["Validated stats.json (schema-checked results & provenance)"]
    Contract["Figure Contract (claim, design, style, target medium)"]
    Router["Deterministic routing + style layers (house, medium, biomedical)"]

    subgraph Renderers["Specialized renderers"]
        Mpl["Matplotlib primitives (scifig.plots.*)"]
        R["R / Bioconductor (ComplexHeatmap, maftools, ComplexUpset)"]
        Genome["Genome tools (pyGenomeTracks, pyCirclize)"]
        Vec["Vector & 3D (Draw.io, BioCartoon, Blender, Manimble)"]
    end

    Compose["Multi-panel composition (Fignimble or standalone)"]
    QC["Automated QC + SHA-256 manifest (geometry, fonts, contrast, contract_statistics)"]
    Outputs["Deliverables: manuscript PDF/SVG, slides/PPTX, poster, web"]

    Input --> Stats
    Input --> Contract
    Stats --> StatsJSON
    StatsJSON --> Contract
    StatsJSON --> Mpl
    Contract --> Router
    Router --> Mpl
    Router --> R
    Router --> Genome
    Router --> Vec
    Mpl --> Compose
    R --> Compose
    Genome --> Compose
    Vec --> Compose
    Compose --> QC
    QC --> Outputs
```

See [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md), [`references/house-style.md`](references/house-style.md), [`references/biomedical-stats.md`](references/biomedical-stats.md), and [`docs/REFERENCE_SOURCES.md`](docs/REFERENCE_SOURCES.md).

## Biomedical statistics and experimental / clinical / genomic plotting

`scifig` includes a clean-room, macOS/Linux-native biostatistical and biomedical plotting extension (independent of GraphPad Prism):

- **Renderer-independent statistical CLI (`scifig stats`)**: wraps `scipy`, `statsmodels`, and `lifelines` lazily (no silent installs) for descriptive summaries (mean, median, SD, SEM, IQR, CI, Wilson/Clopper–Pearson proportions), independent/paired/omnibus/post-hoc comparisons (Student, Welch, Mann–Whitney, paired *t*, Wilcoxon, ANOVA, Welch ANOVA, Kruskal–Wallis, Friedman, Tukey HSD, Dunnett, tie-corrected Dunn, Bonferroni/Holm/BH), categorical tests (Fisher exact, χ², McNemar), correlations (Pearson, Spearman), regressions (OLS, logistic with separation detection), pharmacology (4PL/3PL Hill dose-response, IC50/EC50), survival (Kaplan–Meier, log-rank, Cox PH), and concordance (Bland–Altman, Cohen's κ, Shrout & Fleiss `ICC(1,1)`–`ICC(3,k)`).
- **Structured `stats.json` & external R/Python interoperability**: all analyses emit schema-validated JSON ([`schemas/stats-result.schema.json`](schemas/stats-result.schema.json)); mixed models (`lme4`/`glmmTMB`) and omics pipelines (`DESeq2`/`edgeR`/`limma`) import validated external results through the same schema.
- **Composable, Fignimble-safe primitives (`src/scifig/plots/`)**: zero-`pyplot` Matplotlib primitives accepting `Axes` or `FigureBase` for experimental biology (column scatter/beeswarm, summary error bars, bar+points, box/violin+points, paired dot, grouped scatter, SuperPlot, estimation plot, XY kinetics, dose-response), clinical/oncology (Kaplan–Meier with censoring/CI/risk table, unified forest plot, Bland–Altman, waterfall, swimmer, spider, proportions CI), and genomics (Volcano/MA with DESeq2/edgeR/limma presets, Manhattan/QQ with dense rasterization, PCA/scree, SBS96 mutational spectrum, enrichment dot plot).
- **Statistical integrity & Nature/NEJM annotation policy**: explicit p-values (`p = ...`, `p < 0.001`) by default; mandatory explicit p-values in `survival`/`oncology` (star-only notation rejected); opt-in star brackets for experimental biology; zero fabricated brackets/p-values; explicit error-bar labeling (`SD`/`SEM`/`IQR`/`CI95`); no automatic normality-test gating; automated statistical contract audit (`scifig audit --contract ... --stats ...`).
- **Optional biomedical visual profile**: set `style.domain_profile: "biomedical"` (`styles/domain/biomedical.yaml`) without locking palette, physical dimensions, or journal typography.

See [`references/biomedical-stats.md`](references/biomedical-stats.md) for the complete statistical workflow, integrity invariants, and clean-room boundaries.

## Current capabilities

The repository provides the complete V1.0–V1.4 stack:

- Python style/export/layout helpers under `src/scifig/` and modular Fignimble-safe plotting primitives under `src/scifig/plots/`;
- decoupled biostatistical analysis engine (`src/scifig/stats/`) and autonomous `scifig stats` CLI;
- exact-canvas export by default (tight cropping is opt-in);
- packaged runtime registry, schemas (`figure-contract`, `figure-manifest`, `stats-result`), house style, medium profiles, and optional `biomedical` domain profile;
- Figure Contract creation/validation and deterministic renderer routing;
- versioned paper-palette snapshots with SHA-256 lock, contract binding, thaw/revision, and cross-figure drift audit;
- raster/PDF/SVG/font/glyph/collision/alignment/accessibility/statistical QC (`contract_statistics`), advisory for visual preferences by default;
- reproducibility manifests (`--stats`), environment capture, drift checks, and portable packaging;
- adapters for pyCirclize, pyGenomeTracks, ComplexHeatmap, maftools, ComplexUpset, R forestplot, Bioicons, editable Draw.io, Fignimble, Manimble, BioCartoon, and the external `viz-bio-cell-mol` workflow;
- 47 reusable templates covering experimental biology, clinical/oncology, genomics, model performance, distributions, heatmaps/oncoprints, genome tracks, Circos, UpSet, MAF figures, cohort flow, ML architecture, and biological mechanisms;
- figure-set manifests, cross-figure consistency review, and optional ELN provenance export;
- true manuscript/slides/poster/web derivatives from the same scientific specification;
- PowerPoint-oriented SVG + transparent PNG derivatives and an optional PPTX composition layer;
- conservative caption/alt-text scaffolds and explicit journal-profile verification.

See [`docs/TEMPLATES.md`](docs/TEMPLATES.md), [`docs/ORCHESTRATION.md`](docs/ORCHESTRATION.md), and [`docs/ROADMAP.md`](docs/ROADMAP.md).

## Optional Manimble and BioCartoon resources

Two external resources extend the toolkit without replacing its canonical Figure Contracts or existing renderers:

- **[Manimble](https://pachterlab.github.io/Manimble/)**: macOS 13+ graphical editor for Python/Manim Slides decks, scientific animations, and presentations. `scifig render` generates a reproducible deck handoff or plans conversion of an existing `.manimble` package with `manimbler`. Native PowerPoint/Keynote export happens in the app, not in the package-conversion CLI.
- **[BioCartoon](https://biocartoon.com/)**: searchable catalogue and illustration editor for biomedical SVG/PNG assets. Search and inspect icon metadata with the separate `biocartoon` CLI/MCP, then use `scifig assets biocartoon-acquire` or `scifig assets biocartoon-register` to record selected local assets, their individual credits/licenses and SHA-256 hashes.

These tools are **not automatically installed**. Avoid bulk vendoring artworks; retain their original per-icon licenses. See [the integration guide](docs/EXTERNAL_RESOURCES_MANIMBLE_BIOCARTOON.md) for commands, platform limits, scientific QC, and source references.

**Default illustration workflow:** when a biology figure or slide needs an icon or illustrated object, check BioCartoon first rather than generating a generic replacement from scratch. Prefer visually verified, scientifically accurate existing SVG/PNG assets, and combine them with custom vector layouts, quantitative plots or original/generated elements when necessary. For animated explanations, Manimble can integrate BioCartoon icons with Manim objects. This is a flexible asset-selection preference, not a change to quantitative renderer routing or licensing requirements.

## Install for development

```bash
python -m pip install -e '.[dev,qc]'
pytest
```

Optional modular extras (never installed silently):

```bash
python -m pip install -e '.[stats]'      # scipy + statsmodels for classical biostatistics
python -m pip install -e '.[survival]'   # lifelines (+ pandas) for Kaplan-Meier, log-rank, Cox PH
python -m pip install -e '.[pptx]'       # python-pptx for native PowerPoint deck composition
```

The core intentionally keeps specialized backends external. R/Bioconductor tools, `pyGenomeTracks`, diagrams.net/Draw.io, Blender, and similar tools are not silently installed.

## CLI quick start

> **Using an AI coding agent?** Point your agent to [`AGENTS.md`](AGENTS.md) and [`skills/scientific-figures/SKILL.md`](skills/scientific-figures/SKILL.md) — those files contain the machine-oriented rules and routing tables. The guide below is written for humans working from the terminal.

### 1. Fastest path: from a data table to a publication figure in 3 commands

For a standalone figure, you do not need to set up full manuscript metadata first:

1. **Run the statistical test once** and save a validated `stats.json` file (so restyling or resizing the plot later never re-runs or alters your p-values, confidence intervals, or sample sizes).
2. **Initialize a figure folder** from one of the 47 built-in templates (`scifig template list` lists every template and its required TSV/CSV columns).
3. **Render the figure**: running `scifig render` alone previews the execution plan safely; adding `--execute` writes the vector PDF/SVG output.

```bash
# Compute a Welch t-test (with Hedges' g / mean-difference 95% CI) into stats.json
scifig stats compare data/cohort.tsv --method welch_t --group arm --value readout --out stats.json

# Scaffold contract.yaml + render.yaml for a column-scatter plot
scifig template init column-scatter fig1 \
  --out-dir .scifig/figures/fig1 \
  --data data/cohort.tsv \
  --claim "Treatment increases biomarker readout relative to Control"

# Preview the render plan first, then execute to produce the figure
scifig render .scifig/figures/fig1/render.yaml
scifig render .scifig/figures/fig1/render.yaml --execute
```

### 2. Full manuscript workflow (step by step)

When preparing a multi-figure manuscript, `scifig` adds lightweight checkpoints so every figure stays visually consistent, statistically auditable, and reproducible:

#### a) Discover statistical tests or import external R results
`scifig stats` covers classical biomedical, survival, pharmacology, and agreement analyses via SciPy, statsmodels, and lifelines. If you fit mixed models (`lme4` / `glmmTMB`) or differential expression (`DESeq2` / `edgeR` / `limma`) in R, import and validate those results into the same `stats.json` format:

```bash
scifig stats list-methods
scifig stats validate r_lmm_results.json --import-external --source-file data/cohort.tsv --out stats.json
```

#### b) Plan a Figure Contract and select the right renderer
Before polishing layout, record *what* the figure claims, its target medium (`manuscript`, `slides`, `poster`, `web`), and let `scifig route` pick the appropriate backend (Matplotlib, ComplexHeatmap, pyGenomeTracks, Fignimble, etc.):

```bash
scifig plan fig1 --purpose manuscript --claim "Treatment increases biomarker readout" --figure-type column-scatter
scifig validate .scifig/figures/fig1/contract.yaml
scifig route --contract .scifig/figures/fig1/contract.yaml --write-back
```

#### c) Keep group colors consistent across all figures in a paper
A **Paper Palette** maps recurring biological/clinical entities (e.g. `Control`, `Treatment`, `Resistant`) to consistent colors across Figures 1–6. `freeze` records a SHA-256 snapshot so accidental color drift is caught (you can always run `scifig palette thaw` later to revise colors deliberately):

```bash
scifig palette freeze .scifig/paper-palette.yaml
scifig palette bind .scifig/paper-palette.yaml .scifig/figures/fig1/contract.yaml
```

#### d) Audit quality, lock reproducibility, and derive slide/PowerPoint versions
- `scifig audit` checks the rendered PDF/SVG/PNG for tiny or clipped text, overlapping labels, low contrast, and statistical contract issues (unlabeled error bars, missing multiplicity corrections, or hash drift on `stats.json`).
- `scifig manifest` records SHA-256 checksums of your data, `stats.json`, scripts, outputs, and Python package versions so `scifig repro-check` can verify nothing drifted before submission.
- `scifig derive` re-renders a true 16:9 slide/PowerPoint version with presentation-grade font sizes from the same specification rather than stretching a manuscript image.

```bash
scifig audit results/fig1.pdf results/fig1.svg \
  --palette .scifig/paper-palette.yaml \
  --contract .scifig/figures/fig1/contract.yaml \
  --stats stats.json

scifig manifest .scifig/figures/fig1/contract.yaml \
  --renderer matplotlib --stats stats.json --output results/fig1.pdf \
  --write .scifig/figures/fig1/manifest.json
scifig repro-check .scifig/figures/fig1/manifest.json

scifig derive \
  .scifig/figures/fig1/contract.yaml \
  .scifig/figures/fig1/render.yaml \
  --purpose slides --powerpoint \
  --out-dir derivatives/fig1-ppt
```

See [`docs/CLI.md`](docs/CLI.md) for every subcommand and flag, and [`docs/QC.md`](docs/QC.md) for what each automated audit check means.


## Fignimble: preferred multipanel composer

Use [Fignimble](https://pachterlab.github.io/Fignimble/) first for manuscript multipanel and mixed-media composition; preserve Matplotlib, R/Bioconductor, SVG/Draw.io, BioCartoon and genomic renderers as panel producers. Simple plots and specialized stand-alone figures retain their existing routes. The dependency is optional. Read [Fignimble workflow](docs/FIGNIMBLE_INTEGRATION.md) before authoring, adapting or exporting. Use a verified journal profile rather than assuming an upstream preset is a current mandate. Never overwrite existing scientific sources or silently relabel manuscript references.

For an article-wide non-destructive journal adaptation plan: `scifig set adapt .scifig/figure-set.json --journal 'npj Genomic Medicine' --out-dir derivatives/npj-genmed`. Review and render the new specs; existing specialized figures are explicitly listed for review. No original source is overwritten.

For a supported literal native layout, `scifig journal resize fig1.py --width-mm 180 --out fig1_variant.py` creates a new editable source with proportional panel geometry and unchanged point sizes. Width is explicit, not automatically inferred from an unverified journal preset.

For new journals keep the exact upstream-shaped preset entries in `src/scifig/resources/fignimble_journals.json`; add source-specific verified facts separately using the existing journal profile workflow. Do not label estimated numeric defaults as journal obligations.
