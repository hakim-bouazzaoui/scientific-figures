# Reusable scientific figure templates

The template catalog splits templates into three states:

- `ready`: executable with the core Matplotlib layer;
- `adapter-ready`: executable through a generated specialized-backend plan when the external dependency is available;
- `scaffold-only`: creates a Figure Contract/render scaffold that still requires a domain-specific implementation.

This status is part of the template metadata and should not be hidden by an agent.

## Discover and initialize

```bash
scifig template list --human
scifig template list --category oncology --human
scifig template list --status ready --human
scifig template show column-scatter --human

scifig template init column-scatter fig2a \
  --out-dir .scifig/figures/fig2a \
  --claim "Knockout increases DNA damage foci relative to WT" \
  --data data/fig2a.csv \
  --stats stats/fig2a.json \
  --col group=arm --col value=foci_count \
  --ylabel "Foci / cell" \
  --formats pdf svg png \
  --execute --preview --no-open
```

`scifig template show <template_id> --human` lists required/optional columns, column aliases, supported `render.yaml` / CLI options, and a ready-to-run command example. Initialization writes `contract.yaml`, `render.yaml`, `template.json`, and a short `README.md`. Manuscript Matplotlib templates default to `10.0 pt` base typography, `pdf`/`svg`/`png` outputs, and automatic `domain_profile: biomedical` on biomedical categories (use `--domain-profile none` to opt out). Comma delimiters are auto-detected for `.csv` inputs, arbitrary user column headers can be mapped with `--col CANONICAL=COLUMN` or shorthand flags (`--group`, `--value`, `--replicate`, `--dose`, `--response`, `--duration`, `--event`, etc.), any template-specific option can be passed via repeatable `--opt KEY=VALUE` (such as `--opt show_risk_table=true` or `--opt layout=beeswarm`), and `--no-open` suppresses desktop browser launches when generating `--preview`. Placeholders beginning with `REPLACE_WITH_` remain invalid until resolved.

## Core executable templates

### Model / AI performance

`roc` expects `y_true`, `score`. `pr` expects the same columns. `calibration` expects `y_true`, `probability`. `confusion-matrix` expects `y_true`, `y_pred`.

The core computes only the quantities required to draw these descriptive figures. It does not add statistical comparisons between models unless such an analysis is explicitly supplied or implemented. PR area is labeled as trapezoidal rather than implying a different average-precision convention.

### General distributions & experimental biology

`distribution-box` and `distribution-violin` expect `group`, `value` and delegate to `scifig.plots.make_box_plot` / `make_violin_plot` with deterministic raw-point overlays (and optional `stats` brackets). `distribution-violin` requires at least two observations per group because a density shape cannot be estimated from a singleton. `distribution-histogram` expects `value` with optional `group`; `options.bins` controls the number of bins.

Additional experimental biology templates (`status: ready`, compatible with `Axes` and Fignimble via `scifig.plots`):
- `column-scatter`: deterministic beeswarm/strip/jitter column scatter with explicit labeled summary (`mean_sd`, `mean_sem`, `mean_ci95`, `median_iqr`).
- `summary-errorbar`: group center with mandatory explicit uncertainty label (`sd`, `sem`, `iqr`, `ci95`).
- `bar-points`: zero-baseline bar plot with explicit error bar and deterministic individual observations.
- `grouped-scatter`: multi-factor (`group`, `subgroup`, `value`) dodged scatter with explicit summary.
- `superplot`: nested biological and technical replicates (`group`, `value`, `replicate`); grand summary and stats strictly at the biological-replicate level.
- `estimation-plot`: Fignimble-safe Gardner-Altman / Cumming estimation plot pairing raw data with deterministic bootstrap effect-size 95% CI.
- `xy-kinetics`: XY time-course/kinetic curves (`x`/`time`, `y`/`value`, optional `group`) with explicit error bars or bands.
- `dose-response`: pharmacological dose-response curve (`dose`, `response`, optional `group`) with explicit `dose == 0` vehicle break, fitted 4PL/3PL curve, and IC50/EC50 drop-line.

These templates visualize the supplied observations and optional verified `stats.json` results only; they never invent significance tests, hide exclusions, or auto-switch tests on a normality gate.

### Clinical / longitudinal & oncology

`paired-change` expects `subject`, `state`, `value` (optional `group`) and tracks incomplete subjects honestly without fabricating missing pairs. `patient-timeline` expects `row`, `start`, `end`, `label`. `kaplan-meier` expects `duration`, `event` (optional `group`) and supports censoring ticks, 95% CI bands, Fignimble-safe aligned risk tables, and mandatory explicit log-rank p-values when supplied via `stats` (remaining backward-compatible without `lifelines` or p-values). `forest-simple` expects `label`, `estimate`, `lower`, `upper` and supports log/linear scales (`OR`/`RR`/`HR`/`MD`), aligned numeric columns, subgroups, and summary diamonds.

Additional clinical/oncology templates (`status: ready`):
- `bland-altman`: agreement plot (`m1`, `m2`) with bias, ±1.96 SD limits of agreement, optional 95% CI bands, and direct labels.
- `waterfall`: sorted RECIST best percentage change (`patient`, `change`, optional `group`/`response`) with +20% / -30% reference lines.
- `swimmer`: oncology swimmer extension of patient timelines (`patient`, `duration`, optional `group`, `ongoing`, `event_time`, `event_label`) with sorted bars, ongoing arrows, and milestone markers.
- `spider-trajectory`: per-patient longitudinal trajectories (`patient`, `time`, `change`, optional `group`) with RECIST lines and preserved missing-visit gaps.
- `proportions-ci`: group proportions (`group`, `events`, `total` or binary `event`) with Wilson/Clopper-Pearson 95% CI, explicit `k/n` labels, and optional explicit-p brackets.

### Oncology / genetics & genomics

`cnv-profile` expects `chromosome`, `start`, `end`, `value` and draws the supplied segmented signal without performing segmentation. `variant-lollipop` expects `position`, `label`, with optional `category` / `value`. `signature-exposure` expects `sample`, `signature`, `exposure`; it visualizes exposures that have already been calculated and does not infer or normalize mutational signatures.

Additional genetics/genomics templates (`status: ready`, consuming precomputed results from DESeq2, edgeR, limma, GWAS, or enrichment pipelines):
- `volcano` & `ma-plot`: DESeq2/edgeR/limma-aware differential expression plots with explicit `NA` exclusion accounting and finite `padj == 0` capping (`^` marker).
- `manhattan` & `qq-plot`: GWAS genome-wide association plots with canonical chromosome ordering, $5\times 10^{-8}$ / $10^{-5}$ thresholds, automatic $\lambda_{\mathrm{GC}}$ + 95% beta CI band, and controlled rasterization above 5,000 points.
- `pca-variance`: PCA scatter with `% variance explained` labels, optional ellipses, and Fignimble-safe scree panel.
- `mutational-spectrum`: canonical 96-channel SBS trinucleotide mutational spectrum across 6 pyrimidine classes (distinct from `signature-exposure`), preserving explicit zero vs missing channel honesty.
- `enrichment-dotplot`: pathway/GO/GSEA dot plot (`term`, `gene_ratio`/`NES`, `count`, `padj`) with gene-count size legend and `padj` colorbar.
- **VAF and coverage distributions**: reuse the generic distribution templates (`distribution-histogram`, `distribution-box`, `distribution-violin`, `column-scatter`) directly for VAF in `[0, 1]` and sequencing depth/coverage profiles without duplicating dedicated templates.

## Specialized adapter-backed templates

`oncoprint`, `heatmap`, and `multiomics-heatmap` route to ComplexHeatmap. `multiomics-heatmap` requires `inputs.matrix` and optionally accepts `inputs.top_annotation` (sample annotations) and `inputs.row_annotation` (feature annotations). Annotation tables use the first column as row names; every matrix sample/feature referenced by the corresponding annotation must be present. `options.column_split_field` can split columns by a top-annotation field and `options.row_split_field` can split rows by a row-annotation field. The adapter aligns annotation rows deterministically to the matrix before drawing and stops rather than silently dropping unmatched matrix identifiers.

`genomic-tracks` routes to pyGenomeTracks and requires an explicit genomic region plus a track list. `circos-sv` routes to pyCirclize and uses explicit sector/link tables. `upset` routes to ComplexUpset. `forest-advanced` routes to R forestplot. `maf-oncoplot` and `maf-lollipop` route to maftools, and the adapter plan records analytical function/arguments.

Use:

```bash
scifig render .scifig/figures/fig3/render.yaml
```

first to generate an editable/reproducible plan. Add `--execute` only when you intentionally want the external renderer run. Dependencies are never installed automatically.

## Editable vector templates

`cohort-flow`, `ml-architecture`, and `mechanism-workflow` route to the built-in `drawio-vector` adapter. They expect two tabular inputs: `nodes` with at least `id`, `label`, and `edges` with at least `source`, `target`. Optional node columns include `kind`, `status`, `shape`, `x`, `y`, `width`, and `height`.

Planning itself generates an **uncompressed `.drawio` source** as the editable source of truth plus an SVG review preview. A complete set of explicit `x`/`y` coordinates is preserved; otherwise the adapter uses a deterministic layered layout and validates that every edge references an existing node.

For final PDF/SVG/PNG exports, an installed diagrams.net/Draw.io CLI may be invoked only with explicit `--execute`; it is never installed silently. In mechanism diagrams, `kind=DATA`, `MODEL`, or `ILLUSTRATION` provides a reusable semantic starting point. `ILLUSTRATION` is also dashed, so the distinction is not color-only. These are defaults, not a frozen scientific ontology.

The separate `blender-biomedical` route is available for molecular/cellular 3D and animation and delegates through the `viz-bio-cell-mol` DATA/MODEL/ILLUSTRATION handoff rather than pretending to be a 2D template.

## Visual policy

Templates inherit the house style as a starting point, not a permanent visual lock. A paper palette may be iterated in draft status and snapshotted when useful. Font, contrast, color-separation, and 1.5 pt alignment checks remain advisory by default; use strict mode only for a deliberately rigid final gate.
