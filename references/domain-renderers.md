# Domain renderer selection

The renderer is chosen for scientific fit first. The same visual house can be expressed through multiple backends, but forcing one backend onto every scientific object produces worse figures.

## Matplotlib core

Use for ordinary quantitative plots and mixed manuscript panels:

- bars and intervals;
- distributions;
- scatter/parity;
- trends/longitudinal curves;
- ROC/PR/calibration;
- simple heatmaps;
- simple forest plots;
- custom multi-panel composites.

## pyCirclize

Use for:

- Circos-like genomic views;
- chord diagrams;
- circular genomic tracks;
- comparative genomics;
- circular phylogenies.

It is Matplotlib-based, so prefer returning its `Figure` into the common export/QC layer instead of treating the produced image as an opaque raster.

## pyGenomeTracks

Use when the scientific object is a genome-browser/locus view:

- BigWig signal tracks;
- genes/features from BED/GTF;
- bedGraph/peaks;
- links/arcs;
- Hi-C matrices;
- FASTA/MAF and related track types.

Generate a versioned `tracks.ini`, exact region, command, tool version, and input hashes. Its GPL-3 source remains external.

## ComplexHeatmap

Use for high-dimensional annotated heatmaps and oncoprints where annotations are first-class:

- multi-omic matrices;
- methylation/expression combinations;
- rich clinical/technical annotations;
- genomic alteration oncoprints;
- heatmap lists with aligned annotations.

Keep it in native R/grid rather than reconstructing the same complexity manually in Matplotlib.

## maftools

Use when the input/analysis is MAF-centric cancer genomics:

- cohort oncoplots;
- gene/protein lollipop plots;
- rainfall/hypermutation views;
- somatic interaction plots;
- signatures;
- cohort comparisons;
- GISTIC/CNV-related summaries.

Record analytical parameters because maftools often does more than drawing.

## ComplexUpset

Use for nontrivial intersections among several sets, especially when the figure needs ggplot annotations or highlighted queries. Avoid Venn diagrams for complex multi-set quantitative comparisons by default.

If the complete figure is already built in ComplexHeatmap, its UpSet support may reduce cross-backend complexity.

## forestplot (R)

Use for advanced table-integrated forest plots, multiple confidence intervals per row, mathematical text, custom CI drawing, and rich grid cells.

Use the core Matplotlib forest helper for simple effect-size panels inside a Matplotlib composite.

## Editable vector schematics

Use `drawio-vector` when topology, labels, arrows, and scientific node semantics must remain manually editable for publication. The adapter generates an uncompressed `.drawio` source as the authoritative artifact plus an SVG preview for review.

The input is explicit `nodes + edges`. Complete `x/y` coordinates are preserved when supplied; otherwise a deterministic layered layout is generated. Every edge is validated against an existing node before the source is written. Optional PDF/SVG/PNG export can use a locally installed diagrams.net/Draw.io CLI only after explicit execution; the dependency is never installed silently.

Arrows must have explicit semantics: causal, temporal, data flow, association, activation/inhibition, or purely illustrative. DATA / MODEL / ILLUSTRATION can be used as a starting semantic distinction; ILLUSTRATION is redundantly encoded with a dashed boundary so meaning is not carried by color alone. These defaults may evolve and are not a frozen ontology.

## Bioicons

Bioicons is an asset provider, not a renderer. Search/select SVG assets by scientific meaning and license. Store per-icon provenance and attribution.

## Manimble: animated scientific presentations

`manimble` is an optional external presentation authoring route, not an alternative to Matplotlib, Draw.io, or domain-specific analysis renderers. Its macOS Python/Manim Slides editor supports graphical and code-based editing, builds, mathematical formulas and animated sequences. Use when motion communicates timing, mechanism or procedural progression. The `scifig` adapter creates an editable Python-deck handoff (no executable command) or plans `manimbler` conversion for a **pre-existing** packaged `.manimble` archive to MP4, PDF or HTML. PPTX/Keynote export belongs to the desktop editor. Retain the Python deck as the source; inspect each build and export.

## BioCartoon: illustrated biomedical assets

BioCartoon is **not a renderer**, but it is the **preferred first place to search for existing biological and biomedical illustration assets**. Before drawing or generating common objects (cells, organelles, DNA, proteins, anatomy, laboratory pictograms) from scratch, look for suitable high-quality catalogue artwork. Search with the external CLI/MCP, inspect icon artwork and details, and register each downloaded SVG or PNG with author, credit, license, source collection, SHA-256, and figure usage. Prefer biologically accurate and publication-suitable assets; license and quality requirements are evaluated per icon. Manimble already has an integrated BioCartoon picker, but the same asset metadata must be preserved when figures use its illustrations.

This is an **asset-first, not asset-only** policy: reuse existing icons when scientifically appropriate, then compose or refine them with Draw.io/custom SVG, native Matplotlib/R plots, annotations, or a limited new/generated illustration to depict something absent from the catalogue. Do not replace quantitative results with decorative icons. Keep colors and line weights consistent, review all biological details and licensing, and record any changes. For animated decks, Manimble can combine BioCartoon imagery with original Manim objects.
Full detail: `docs/EXTERNAL_RESOURCES_MANIMBLE_BIOCARTOON.md`.

## Molecular/cellular 3D and animation

Delegate to `hakim-bouazzaoui/viz-bio-cell-mol` when 3D, molecular structure, reaction-diffusion, or biological animation is genuinely informative.

Its DATA / MODEL / ILLUSTRATION classification remains authoritative. Do not add 3D or motion merely for visual impact.
