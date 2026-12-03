# scientific-figures

`scientific-figures` (`scifig`) is a Python library and CLI for statistical analysis, scientific plotting, multi-panel figure assembly, and automated layout quality control. It outputs vector masters (`PDF`, `SVG`), high-DPI rasters (`PNG`), and presentation decks (`PPTX`) from a single reproducible specification.

![Seven-panel translational oncology figure generated with scifig](docs/assets/example-multipanel.png)

*Synthetic translational oncology figure rendered end to end by [`examples/multipanel_oncology.py`](examples/multipanel_oncology.py): **(a)** 4-parameter Hill dose-response with WT selectivity control, **(b)** nested in vivo Ki-67 SuperPlot (`N = 4` cohorts per arm, Dunnett test vs Vehicle), **(c)** DESeq2 differential RNA-seq Volcano plot, **(d)** Phase II RECIST v1.1 Waterfall with Wilson 95% CI response rate, **(e)** matched longitudinal Spider trajectories, **(f)** progression-free survival Kaplan-Meier curves with at-risk table, and **(g)** multivariable Cox proportional hazards Forest plot on the same cohort.*

## Why scifig

Research scripts often mix statistical tests, Matplotlib tweaks, color hex codes, and journal resizing in one file. Reformatting a figure for a revision or a talk then means editing code by hand and hoping nothing broke. `scifig` separates those steps:

- **Statistics run once and stay auditable.** `scifig stats` runs classical tests through SciPy, statsmodels, and lifelines (or validates external R outputs from `lme4` and `DESeq2`) and writes a schema-checked `stats.json` file. Changing figure width, colors, or fonts never recalculates or alters your numbers.
- **Built-in plots compose with specialized tools.** `scifig.plots` covers everyday experimental biology, clinical oncology, and genomics panels in Matplotlib, while heatmaps, oncoprints, genome tracks, schematics, and 3D scenes route to ComplexHeatmap, maftools, pyGenomeTracks, pyCirclize, BioCartoon, Draw.io, [Fignimble](https://pachterlab.github.io/Fignimble/), or Blender.
- **Scientific and visual checks catch defects early.** Error bars must state their measure (`SD`, `SEM`, `IQR`, `CI95`), survival and oncology panels print exact p-values, and `scifig audit` checks rendered PDFs, SVGs, and PNGs for unreadable font sizes, colliding labels, low contrast, and file hash drift.
- **One specification targets paper, slides, poster, and web.** Paper palettes keep group colors consistent across Figures 1 to 6, and `scifig derive` re-renders 16:9 slide or poster versions with appropriate type sizes.

## How it works

```mermaid
flowchart TD
    Data["Raw data and study design (TSV, CSV, MAF, matrices)"]
    Stats["Statistical analysis: scifig stats (SciPy, statsmodels, lifelines) or R (lme4, DESeq2)"]
    JSON["Validated stats.json (effect sizes, CIs, raw and adjusted p-values)"]
    Contract["Figure Contract and style routing (journal width, paper palette, target medium)"]

    subgraph Backends["Rendering backends"]
        direction LR
        Mpl["scifig.plots (biology, oncology, genomics)"]
        RBio["R and Bioconductor (ComplexHeatmap, maftools)"]
        Gen["Genome tracks and Circos (pyGenomeTracks, pyCirclize)"]
        Illus["Schematics and 3D (BioCartoon, Draw.io, Blender)"]
    end

    Compose["Multi-panel composition (Fignimble or standalone)"]
    Audit["scifig audit and SHA-256 manifest (fonts, collisions, contrast, stats)"]
    Deliver["Outputs: Manuscript PDF and SVG, Slides and PPTX, Poster, Web"]

    Data --> Stats
    Stats --> JSON
    JSON --> Contract
    Contract --> Mpl
    Contract --> RBio
    Contract --> Gen
    Contract --> Illus
    Mpl --> Compose
    RBio --> Compose
    Gen --> Compose
    Illus --> Compose
    Compose --> Audit
    Audit --> Deliver

    classDef step fill:#FFFFFF,stroke:#334155,stroke-width:1.2px,color:#0F172A
    classDef check fill:#EFF6FF,stroke:#1D4ED8,stroke-width:1.5px,color:#0F172A
    classDef out fill:#F0FDF4,stroke:#15803D,stroke-width:1.5px,color:#0F172A
    class Data,Stats,Contract,Mpl,RBio,Gen,Illus,Compose step
    class JSON,Audit check
    class Deliver out
```

## Statistical methods and plot types

| Domain | Statistical analyses (`scifig stats`) | Plot primitives and adapters |
|---|---|---|
| Experimental biology | Mean, median, SD, SEM, IQR, CIs; Student, Welch, Mann-Whitney, paired *t*, Wilcoxon; ANOVA, Welch ANOVA, Kruskal-Wallis, Friedman; Tukey, Dunnett, tie-corrected Dunn; Holm, Bonferroni, BH; Pearson, Spearman; OLS; 4PL and 3PL Hill dose-response (IC50, EC50) | Column scatter and beeswarm, summary error bars, bar with points, box and violin with points, paired dot plot, grouped scatter, SuperPlot (biological vs technical replicates), estimation plot, XY kinetics, dose-response |
| Clinical and oncology | Kaplan-Meier, log-rank, Cox PH; Fisher exact, chi-square, McNemar; Wilson and Clopper-Pearson proportions; logistic regression; Bland-Altman, Cohen's kappa, Shrout and Fleiss `ICC(1,1)` to `ICC(3,k)` | Kaplan-Meier with censoring, CI, and risk table; forest plot (OR, RR, HR, MD); Bland-Altman; RECIST waterfall, swimmer, and spider plots; proportions with CI |
| Genetics and genomics | Precomputed `DESeq2`, `edgeR`, `limma`, GWAS, and pathway tables validated or imported via `stats.json` | Volcano and MA plots, Manhattan and QQ plots ($\lambda_{\mathrm{GC}}$ and dense cloud rasterization), PCA and scree, SBS96 mutational spectrum, enrichment dot plot, ComplexHeatmap, maftools, pyGenomeTracks, pyCirclize, ComplexUpset |
| Schematics, slides, and 3D | Provenance and per-asset license tracking (`scifig assets`) | BioCartoon biomedical icons, editable Draw.io cohort/mechanism diagrams, [Fignimble](https://pachterlab.github.io/Fignimble/) multi-panel layouts, [Manimble](https://pachterlab.github.io/Manimble/) animated decks, Blender molecular/cellular handoff |

## Installation

```bash
python -m pip install -e '.[dev,qc]'
```

Analytical and presentation packages are modular extras so you only install what your project uses:

```bash
python -m pip install -e '.[stats]'      # scipy and statsmodels for biostatistics
python -m pip install -e '.[survival]'   # lifelines and pandas for survival models
python -m pip install -e '.[pptx]'       # python-pptx for slide deck assembly
```

## Quick start

### Python API

Every function in `scifig.plots` draws onto a standard Matplotlib `Axes` (or `SubplotSpec` / `Figure` for multi-part panels such as Kaplan-Meier risk tables), so you can combine panels freely in Python scripts or Fignimble projects:

```python
import matplotlib.pyplot as plt
from scifig.export import finalize_figure
from scifig.layout import add_panel_label
from scifig.plots import make_kaplan_meier, make_superplot
from scifig.stats import compare_independent, kaplan_meier

fig = plt.figure(figsize=(9.5, 4.2))
gs = fig.add_gridspec(1, 2, wspace=0.30)

# Panel a: biological-replicate SuperPlot with Welch t-test
ax_a = fig.add_subplot(gs[0, 0])
sp_stats = compare_independent(veh_means, trt_means, group_names=("Vehicle", "Drug"), method="welch_t")
make_superplot(ax_a, groups, values, replicates, summary="mean_sd", stats=sp_stats, ylabel="Readout")
add_panel_label(ax_a, "a", dx_pt=-26, dy_pt=6, fontsize=11, ha="left")

# Panel b: Kaplan-Meier curve + aligned risk table
km_stats = kaplan_meier(durations, events, groups=arms)
res = make_kaplan_meier(gs[0, 1], stats=km_stats, show_risk_table=True, xlabel="Months")
add_panel_label(res["ax_km"], "b", dx_pt=-26, dy_pt=6, fontsize=11, ha="left")

finalize_figure(fig, "results/fig1", formats=["pdf", "svg", "png"], dpi=300)
```

### Command line: one dataset, one figure

For a standalone plot from a TSV or CSV table, run the test once into `stats.json`, initialize one of the 47 built-in templates (`scifig template list` shows them all), preview the render plan, and execute it:

```bash
scifig stats compare data/cohort.tsv --method welch_t --group arm --value readout --out stats.json

scifig template init column-scatter fig1 \
  --out-dir .scifig/figures/fig1 \
  --data data/cohort.tsv \
  --claim "Treatment increases biomarker readout relative to Control"

scifig render .scifig/figures/fig1/render.yaml            # dry-run plan
scifig render .scifig/figures/fig1/render.yaml --execute  # write PDF / SVG
```

### Command line: full manuscript workflow

When preparing a multi-figure paper, four extra commands keep colors, quality checks, and provenance aligned across revisions:

**1. Browse methods or import R models.** Inspect supported statistical flags with `list-methods`, or validate external R summaries (`lme4`, `glmmTMB`, `DESeq2`) into `stats.json`:

```bash
scifig stats list-methods
scifig stats validate r_lmm_results.json --import-external --source-file data/cohort.tsv --out stats.json
```

**2. Record a Figure Contract and select a renderer.** Write down the figure's claim and target medium (`manuscript`, `slides`, `poster`, `web`), then resolve the matching backend:

```bash
scifig plan fig1 --purpose manuscript --claim "Treatment increases biomarker readout" --figure-type column-scatter
scifig validate .scifig/figures/fig1/contract.yaml
scifig route --contract .scifig/figures/fig1/contract.yaml --write-back
```

**3. Share a paper palette across figures.** Map recurring groups (`Control`, `Treatment`, `Resistant`) to consistent colors across the manuscript. `freeze` records a SHA-256 snapshot so accidental changes get flagged (`scifig palette thaw` re-opens it whenever you want to revise colors):

```bash
scifig palette freeze .scifig/paper-palette.yaml
scifig palette bind .scifig/paper-palette.yaml .scifig/figures/fig1/contract.yaml
```

**4. Audit outputs, lock checksums, and derive slides.** Inspect the rendered files for font, collision, contrast, or statistical issues, write a reproducibility manifest, and render a 16:9 slide derivative:

```bash
scifig audit results/fig1.pdf results/fig1.svg \
  --palette .scifig/paper-palette.yaml \
  --contract .scifig/figures/fig1/contract.yaml \
  --stats stats.json

scifig manifest .scifig/figures/fig1/contract.yaml \
  --renderer matplotlib --stats stats.json --output results/fig1.pdf \
  --write .scifig/figures/fig1/manifest.json
scifig repro-check .scifig/figures/fig1/manifest.json

scifig derive .scifig/figures/fig1/contract.yaml .scifig/figures/fig1/render.yaml \
  --purpose slides --powerpoint --out-dir derivatives/fig1-ppt
```

## Documentation

- [`references/biomedical-stats.md`](references/biomedical-stats.md): statistical methods, p-value and error-bar conventions, external R imports, and `biomedical` style profile
- [`docs/TEMPLATES.md`](docs/TEMPLATES.md): catalog of all 47 templates, expected columns, and specialized adapters
- [`docs/CLI.md`](docs/CLI.md): full CLI reference (`plan`, `route`, `stats`, `render`, `audit`, `manifest`, `derive`, `set`, `journal`)
- [`docs/FIGNIMBLE_INTEGRATION.md`](docs/FIGNIMBLE_INTEGRATION.md): multi-panel manuscript composition and journal adaptation with Fignimble
- [`references/editorial-illustration.md`](references/editorial-illustration.md) and [`docs/EXTERNAL_RESOURCES_MANIMBLE_BIOCARTOON.md`](docs/EXTERNAL_RESOURCES_MANIMBLE_BIOCARTOON.md): conceptual schematics, BioCartoon icon curation, and Manimble presentations
- [`docs/QC.md`](docs/QC.md) and [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md): automated quality gates, provenance manifests, and system design

Coding agents working in this repository read [`AGENTS.md`](AGENTS.md) and [`skills/scientific-figures/SKILL.md`](skills/scientific-figures/SKILL.md).
