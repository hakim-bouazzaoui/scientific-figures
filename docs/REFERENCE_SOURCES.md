# Reviewed reference sources

This document records the upstream projects used to design `scientific-figures`. It is not a dependency lockfile and does not imply code was copied.

## ChenLiu-1996/figures4papers

Role: primary visual reference for the default quantitative house style.

Observed conventions retained by clean reimplementation:

- Helvetica/Arial-like sans typography;
- compact panels commonly around 15–16 pt base type and large comparison plots around 24 pt;
- strong axes, commonly about 2–3 pt, with standard top/right spines removed;
- frameless legends;
- recurring blue/green/red/neutral visual semantics;
- exact base palette documented in `styles/house-figures4papers.yaml`;
- direct numeric labels for bar comparisons when useful;
- black edges, hatches, and alpha as redundant encodings in appropriate bar/ablation designs;
- large/wide canvases when that is what preserves readable multi-metric comparisons;
- dedicated legend panels when useful;
- editable SVG text;
- 300 dpi ordinary raster output and 600 dpi for some dense figures;
- conceptual figures may use thinner lines/lighter alpha than quantitative comparison figures;
- heatmap annotation text should respond to cell luminance.

Important boundary: the upstream repository is licensed CC BY-NC 4.0. This project therefore does not vendor its scripts or documentation; it independently implements the observed design system and keeps this attribution.

## enesgul23/scientific-figure-skills

Role: workflow/governance reference.

Concepts adopted in reduced form:

- figure intake / explicit scientific intent;
- renderer registry;
- figure-local persistent state;
- dataset/source registry;
- visual claim/provenance tracking;
- SHA-256 reproducibility locks;
- render-quality audit (missing/empty/near-empty outputs, dimensions, SVG text checks);
- semantic-color and multi-panel checks;
- output packaging;
- journal style status as estimated vs verified.

Not adopted wholesale:

- platform-specific duplicated Codex/Claude trees;
- dozens of user-facing command aliases;
- a large state machine for tasks that can stay simple.

Upstream license: MIT.

## Yuan1z0825/nature-skills — nature-figure

Role: multi-panel scientific reasoning and rendered QA.

Concepts adopted:

- figure contract before final rendering;
- one main Results-level question per main manuscript figure;
- panels assigned distinct inferential roles;
- claim escalation rather than dashboard assembly;
- physical rendered plot-area alignment;
- explicit exemptions for intentionally asymmetric layouts;
- rendered PDF text/collision checks;
- final-size visual review after automated QA;
- journal requirements separated from visual observations and tagged by verification status.

The project currently uses 1.5 pt as the default comparable-panel alignment tolerance because it is a practical physical QC threshold demonstrated by the upstream workflow; it is not presented as an official Nature rule.

Upstream license: Apache-2.0.

## qhy991/Scientific-Figure-Design

Role: editable vector schematics, paper-level palette governance, and machine-readable aesthetic constraints.

Concepts adopted:

- claim-first figure contract;
- editable source as the source of truth for schematics;
- paper-level semantic palette with `draft`/`frozen` status;
- palette identifier + SHA-256 binding across a figure set;
- restrained typography/stroke/color rules;
- explicit icon provenance;
- validation of contrast, palette, typography, strokes, and source metadata.

Generic 85/178 mm widths from that project are treated as generic profiles, not universal journal requirements. A verified target-journal profile overrides them.

Upstream license: MIT; bundled third-party assets retain their own licenses.

## rougier/scientific-visualization-book

Role: technical design reference, especially typography, color, layout, coordinates, and transformations.

Principles integrated into our own documentation:

- typography matters even in text-light figures and should be internally coherent;
- type sizes are physical quantities and should be judged at final physical size;
- select the colormap family according to the variable (sequential, diverging, cyclic, qualitative);
- a diverging scale needs a meaningful center; asymmetric ranges may require two-slope normalization;
- sRGB interpolation is not perceptually uniform;
- alpha compositing changes perceived density and should be used intentionally;
- GridSpec-like explicit layout models are preferable for complex multi-panel geometry;
- physical-point transforms are robust for panel labels and annotations independent of axes aspect.

License boundary: book prose is CC BY-NC-SA 4.0; code uses a permissive BSD-like license. We cite and independently rewrite concepts rather than copying the book text.

## duerrsimon/bioicons

Role: optional searchable source of biomedical SVG assets.

Each icon has its own author/license. The website code being MIT does not make the complete icon library MIT. Any used icon must be recorded individually with author, license, source, and modifications.

## deeptools/pyGenomeTracks

Role: external genomic-track renderer.

Useful for BigWig, BED/GTF, bedGraph, peaks, links/arcs, Hi-C matrices, FASTA, MAF and related browser-style locus panels. It supports configuration-driven physical width/height, fonts, track heights, orientation, overlays, and PDF/SVG/PNG export.

Integration policy: generate/version `tracks.ini` plus the exact command and input hashes. Do not vendor source.

Upstream license: GPL-3.0.

## moshi4/pyCirclize

Role: circular scientific rendering.

Useful for Circos/chord plots, circular genomic tracks, comparative genomics, phylogenetic trees, and some radar layouts. Because it is Matplotlib-based and exposes the figure/axes, it can participate in the core Matplotlib style/export/QC path.

Upstream license: MIT.

## jokergoo/ComplexHeatmap

Role: R renderer for complex annotated heatmaps and oncoprints.

Prefer it when multiple heatmaps/annotations or rich genomic alteration encodings are central. It also supports UpSet-like layouts; when the surrounding figure is already ComplexHeatmap-centric, staying in that renderer may be simpler than crossing toolchains.

Upstream license: MIT.

## PoisonAlien/maftools

Role: R analysis + visualization backend for somatic cancer genomics.

Relevant figure families include oncoplots, lollipop/domain plots, rainfall plots, somatic interactions, signatures, cohort comparisons, survival/CNV/GISTIC-related views and other MAF-centric analyses.

Because maftools can perform analysis as well as rendering, manifests must record the analytical function and material parameters, not only plotting style.

Upstream license: MIT.

## krassowski/complex-upset

Role: extensible ggplot2/patchwork UpSet renderer.

Preferred for complex set-intersection figures requiring annotations, queries, and ggplot-level composition. Use ComplexHeatmap's own UpSet path when already composing a ComplexHeatmap figure.

Upstream license: MIT.

## gforge/forestplot

Role: advanced R forest renderer.

Use for table-integrated forest figures, multiple confidence intervals per row, rich grid text, and custom confidence interval drawing. Use the core Matplotlib forest helper for simple forest panels embedded in an otherwise Matplotlib figure.

Upstream license: GPL-2.0; use as an external dependency, do not vendor source.

## pachterlab/Manimble

Role: optional scientific slide authoring, animation and macOS graphical editing of Python/Manim Slides decks.

Verified via upstream README, engine architecture/protocol, AI-agent guide, package CLI, export documentation and BioCartoon picker/SVG preparation. The editor runs on macOS 13+; its engine is Python. A portable `.manimble` archive is convertible with the separate `manimbler` CLI to MP4/PDF/HTML, but PowerPoint/Keynote authoring/export occurs in the GUI. Existing scientific-figures contracts and editable code remain source of truth. No upstream code is copied.

Upstream license: BSD-2-Clause. References: https://github.com/pachterlab/Manimble and https://pachterlab.github.io/Manimble/

## josephrich98/biocartoon and biocartoon-app

Role: optional searchable biomedical illustration and icon source plus standalone figure editor, with existing Manimble picker interoperability.

Verified CLI/MCP commands, SQLite asset metadata including per-item credit/license, SVG/PNG availability, source collections and catalog count from the upstream README/source. Integrate by an external CLI and local asset-provenance records, not by bulk vendoring code or icons. Inspect icons for scientific suitability and keep versioned hashes/credits.

The catalogue and CLI code are BSD-2-Clause; the graphical desktop/web editor is AGPL-3.0-or-later. Artwork remains under each item's upstream license (including public domain, CC0, CC BY, CC BY-SA, MIT/BSD). References: https://github.com/josephrich98/biocartoon, https://github.com/josephrich98/biocartoon-app and https://biocartoon.com/


## Fignimble

- https://github.com/pachterlab/Fignimble (BSD-2-Clause, Lior Pachter, 2026); API target 0.3.2; https://pachterlab.github.io/Fignimble/.
- No upstream engine is vendored. Local journal extensions reproduce its data schema, not an independent engine. See upstream LICENSE and dependency licenses (including PyMuPDF) before redistribution.

## Biomedical statistics and plotting references (clean-room methodological inspirations)

The biomedical extension independently implements clean-room Matplotlib primitives and statistical wrappers using modular optional Python libraries (`scipy` BSD-3-Clause, `statsmodels` BSD-3-Clause, `lifelines` MIT). No code, palettes, themes, or templates were copied from the following references:

- **Achuan-2/prism-plot** (https://github.com/Achuan-2/prism-plot, MIT): Methodological reference for semantic column/XY experimental layouts, strict non-fabrication of p-values, results-linked significance brackets, and SHA-256 statistical provenance. GraphPad Prism is proprietary and Windows-bound; `scifig` provides an independent open-source macOS/Linux workflow.
- **csdaw/ggprism** (https://github.com/csdaw/ggprism, **GPL >= 3.0**): Conceptual reference for clean biomedical axis conventions (outward ticks, open top/right spines, uncluttered error bars). Zero code or themes copied due to GPL boundary.
- **kassambara/ggpubr** (https://github.com/kassambara/ggpubr, **GPL >= 2**): Conceptual reference for publication-oriented experimental comparison plots and p-value annotations. Zero code copied due to GPL boundary.
- **jbengler/tidyplots** (https://github.com/jbengler/tidyplots, MIT): Conceptual reference for modular composition of tidy scientific plot layers. Zero code copied.
- **trevismd/statannotations** (https://github.com/trevismd/statannotations, MIT): Conceptual reference for non-overlapping horizontal tiering of pairwise statistical brackets. Clean-room greedy interval scheduler implemented independently in `src/scifig/plots/annotations.py`.
- **Methodological literature**: Lord et al. (JCB 2020) for SuperPlots separating biological and technical replicates; Ho et al. (Nature Methods 2019) for Gardner–Altman/Cumming estimation plots; Shrout & Fleiss (Psychological Bulletin 1979) Table 2 for explicit ICC(1,1)–ICC(3,k) formulations; Bland & Altman (Lancet 1986) for limits of agreement; COSMIC SBS96 canonical pyrimidine-context mutational spectrum ordering.

