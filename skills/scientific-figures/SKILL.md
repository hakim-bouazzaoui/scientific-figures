---
name: scientific-figures
description: >-
  Plan, create, revise, audit, and export scientific figures for manuscripts,
  presentations, posters, and reports. Route each task to the appropriate
  quantitative, genomic, biomedical, vector, or 3D renderer while preserving
  the project style, scientific provenance, and final-size quality controls.
---

# Scientific Figures

This skill is intentionally platform-neutral. The same directory can be referenced or linked from Codex, Claude Code, Cursor, or another agent environment.

## Core rule

A figure is a scientific communication artifact, not decoration. Preserve the supplied evidence and make the visual encoding serve the claim.

## Routing procedure

1. Read the task, available data, and target medium.
2. For a nontrivial figure, create or update a Figure Contract following `schemas/figure-contract.schema.json`.
3. Read `assets/render_registry.json` and choose the renderer by scientific/data fit before aesthetic preference.
4. Read only the references needed for the task:
   - quantitative house style -> `references/house-style.md`
   - typography/color/layout/transforms -> `references/visual-foundations.md`
   - multi-panel manuscript figure -> `references/multipanel.md`
   - domain or specialized renderer -> `references/domain-renderers.md`
   - third-party assets -> `docs/LICENSES_AND_ASSETS.md`
5. Apply the house style unless the user or target venue supplies a different profile.
6. Render the same scientific specification separately for manuscript/slides/poster when more than one medium is requested; do not merely resize a raster.
7. Run QC appropriate to `draft`, `review`, or `final` status.
8. Preserve code, configuration, transforms, source paths, and hashes needed to reproduce the final output.

## Renderer policy

Do not force all figures through one backend.

- Matplotlib: default quantitative and mixed panels.
- pyCirclize: circular/chord/genome/phylogeny.
- pyGenomeTracks: locus and genome-browser tracks.
- ComplexHeatmap: complex annotated heatmaps and oncoprints.
- maftools: MAF-centric cancer genomics and associated analyses.
- ComplexUpset: complex set intersections.
- R forestplot: advanced table-integrated forest plots.
- Draw.io-compatible vector workflow: editable mechanism/workflow schematics.
- `viz-bio-cell-mol`: specialized molecular/cellular 3D and animation.

Missing dependencies are reported, not silently installed.

## Style priority

Apply style in this order:

1. scientific constraints and data meaning;
2. frozen paper palette and recurring semantic mappings;
3. target journal/venue requirements when verified;
4. medium profile;
5. domain profile;
6. default house style;
7. figure-specific documented exceptions.

## Multi-panel policy

A manuscript figure should normally answer one major Results-level question. Panels should contribute different inferential roles rather than repeat metrics. Use physical alignment checks for comparable panels and record intentional exceptions.

## Integrity gates

Never:

- fabricate values or biological mechanisms;
- hide exclusions;
- use a color scale inconsistent with the variable type;
- imply statistical certainty not present in the data;
- change semantic colors across a figure set without recording the decision;
- claim a journal profile is verified unless current official/user-provided guidance was checked;
- treat third-party icons as license-free.

## Project state

Canonical agent-independent state belongs under `.scifig/`, for example:

```text
.scifig/
  project.yaml
  paper-palette.yaml
  datasets.json
  figures/<figure_id>/contract.yaml
  figures/<figure_id>/manifest.json
  figures/<figure_id>/audit.jsonl
```

Do not make `.codex/` or `.claude/` the canonical scientific record.
