# Reusable scientific figure templates

The template catalog is deliberately split into three states:

- `ready` — executable with the core Matplotlib layer;
- `adapter-ready` — executable through a generated specialized-backend plan when the external dependency is available;
- `scaffold-only` — creates a Figure Contract/render scaffold but still requires a domain-specific implementation.

This status is part of the template metadata and should not be hidden by an agent.

## Discover and initialize

```bash
scifig template list
scifig template list --category oncology
scifig template list --status ready
scifig template show oncoprint

scifig template init roc fig2a \
  --out-dir .scifig/figures/fig2a \
  --claim "The model discriminates pathogenic from benign variants" \
  --data data/fig2a.tsv
```

Initialization writes a `contract.yaml`, `render.yaml`, `template.json`, and a short local README. Placeholder paths beginning with `REPLACE_WITH_` must be resolved explicitly before rendering.

## Core executable templates

### Model / AI performance

`roc` expects `y_true`, `score`. `pr` expects the same columns. `calibration` expects `y_true`, `probability`. `confusion-matrix` expects `y_true`, `y_pred`.

The core computes only the quantities required to draw these descriptive figures. It does not add statistical comparisons between models unless such an analysis is explicitly supplied/implemented. PR area is labeled as trapezoidal rather than implying a different average-precision convention.

### General distributions

`distribution-box` and `distribution-violin` expect `group`, `value`. The box template overlays deterministic raw points rather than adding random jitter. The violin template requires at least two observations per group because a density shape cannot be estimated from a singleton. `distribution-histogram` expects `value` with optional `group`; `options.bins` controls the number of bins.

These templates visualize the supplied observations only. They do not run significance tests, remove outliers, transform values, or select groups implicitly.

### Clinical / longitudinal

`paired-change` expects `subject`, `state`, `value`. `patient-timeline` expects `row`, `start`, `end`, `label`; it uses the supplied numeric temporal coordinates and never invents distances between events. `kaplan-meier` expects `duration`, `event`, with optional `group`. It draws the empirical KM estimate but does not fabricate confidence intervals or a log-rank p-value. `forest-simple` expects `label`, `estimate`, `lower`, `upper`.

### Oncology / genetics

`cnv-profile` expects `chromosome`, `start`, `end`, `value` and draws the supplied segmented signal without performing segmentation. `variant-lollipop` expects `position`, `label`, with optional `category` / `value`. `signature-exposure` expects `sample`, `signature`, `exposure`; it visualizes exposures that have already been calculated and does not infer or normalize mutational signatures.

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
