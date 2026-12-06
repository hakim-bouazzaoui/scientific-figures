# Domain Renderer Selection (R 9-Domain Ecosystem, Python & Vector Composition)

The renderer is chosen for **scientific fit, typographic precision, and reproducibility first**. `scifig` shares one canonical design-token bridge (`scifig.tokens` -> Matplotlib `rcParams` and `r/scifig_theme.R`) across backends so forcing every scientific object into Matplotlib alone is never necessary.

## Smart R-vs-Matplotlib Routing Policy (`scifig route --backend auto|r|python`)

- **Prefer R (`--backend r` or dedicated R routes)** where R's grammar of graphics, publication typography, statistical/uncertainty geoms, and specialist domain ecosystems excel (rainclouds/Bayesian slabs, clinical CONSORT/alluvial/survival/forest tables, multi-omic heatmaps & Hi-C tracks, phylogenetics, networks/PDE fields, SHAP/causal DAGs, and publication tables).
- **Keep Matplotlib (`--backend python` / `scifig.plots`)** for zero-R CLI templates (`scifig template init ... --execute`), native Fignimble `Axes`/`SubplotSpec` multi-panel scripts, microscopy/image overlays, `pyCirclize` circular canvases, and pure-Python workflows.
- **Compose cleanly across engines**: use [Fignimble](../docs/FIGNIMBLE_INTEGRATION.md) for Python-native `Axes` + external PDF/SVG composites, or **Pure-Vector SVG Composition (`scifig compose` / `svg-compose`)** for assembling transparent R `svglite`, Matplotlib, and editable vector panels into one Swiss-grid plate.
- **Strict clean-room boundary**: all R packages execute via external `Rscript` subprocesses (`scifig.r.runner`). Zero `rpy2`, zero silent installs (`scifig r install-plan` emits read-only scripts), zero vendoring.

---

## Cross-Discipline R Publication Ecosystem (101 CRAN/Bioconductor Libraries Across 9 Domains)

Browse locally with `scifig r catalog [--tier ...] [--domain ...] [--figure-type ...] --human`, inspect your environment with `scifig r doctor --human`, and materialize the shared theme via `scifig r init-theme --out r/scifig_theme.R`.

### 1. Core R Publication Stack (`core` — 11 CRAN packages)
- **`ggplot2`** (MIT): primary grammar-of-graphics engine; use `scifig_pt(pt)` (`pt / .pt`) for `geom_text` and `scifig_lwd(pt)` (`pt / ((72.27/25.4)*0.75)`) for journal-exact linewidths.
- **`svglite`** (GPL-2.0-or-later): editable pure-vector SVG device preserving true `<text>` elements, exact `textLength`, transparent backgrounds, and `system_fonts` binding. Always open `svglite` **before** calling `consort::build_grid()` or `cowplot::plot_grid()`.
- **`ragg`** (MIT): anti-aliased FreeType/HarfBuzz high-DPI PNG/TIFF device via `systemfonts`.
- **`patchwork`** (MIT): spine-aligned R-only multi-panel assembly with automatic tags and guide collection; set `plot.background = element_rect(fill = NA, color = NA)` for transparent plate embedding.
- **`marquee`** (MIT, HarfBuzz Markdown) & **`ggtext`** (GPL-2.0-only, `element_markdown`): inline colored/bold/italic rich typography in titles, axes, and annotations. Prefer `marquee` for MIT stacks and HarfBuzz ligatures.
- **`systemfonts`** (MIT), **`scales`** (MIT), **`dplyr`** (MIT), **`tidyr`** (MIT), **`jsonlite`** (MIT): exact Arial/Liberation Sans font resolution, SI/log/percent axis labels, tidy transforms, and the `StyleTokens` / `stats.json` / anchor JSON bridge.

### 2. Composition, Faceting, Selective Rasterization & Perceptual Scales (`layout_and_scales` — 17 CRAN packages)
- **Layouts & nested facets**: `cowplot` (GPL-2.0-only; always set `cowplot::set_null_device('cairo')`), `aplot` (Artistic-2.0, axis-aligned marginal tracks for `ggtree`/heatmaps), `ggh4x` (MIT: `facet_nested`, `facetted_pos_scales`, `force_panelsizes`), `ggside` (MIT: facet-compatible marginal distributions), `ggforce` (MIT: `facet_zoom`, `geom_mark_hull`, Bézier curves, Voronoi, sina).
- **Typography & multi-scale clarity**: `ggrepel` (GPL-3.0-only; always pass an explicit `seed = 42`), `geomtextpath` (MIT: direct labels curved along contours/ROC/scaling curves), `ggfittext` (GPL-2.0-only; enforce `min.size >= 5.5` pt), `ggnewscale` (GPL-3.0-only), `gghighlight` (MIT), `ggblend` (MIT: order-independent Porter-Duff/multiply blending).
- **Dense-cloud hybrid vector/raster**: `ggrastr` (MIT: `rasterise(geom_point(), dpi = 300)` keeps axes, thresholds, and gene/SNP labels editable vector while rasterizing `> 5,000` points) and `scattermore` (GPL-3.0-or-later: C-speed rasterization for 100k–10M single-cell points).
- **Perceptual colormaps & CVD accessibility**: `scico` (MIT: Crameri `batlow`, `vik`, `roma`, `oslo`, `lipari`), `viridisLite` (MIT: `viridis`, `cividis`, `mako`, `rocket`), `colorspace` (BSD-3-Clause: HCL balance + CVD simulation), `ggpattern` (MIT: vector hatching for grayscale/CVD print accessibility).

### 3. Statistics, Uncertainty, Distributions & Bayesian Inference (`stats_uncertainty` — 17 CRAN packages)
- **Distributions & uncertainty**: `ggdist` (GPL-3.0-or-later: gold-standard rainclouds via `stat_halfeye` + `stat_dots`, quantile dotplots, gradient slabs, Bayesian posteriors), `ggridges` (GPL-2.0-only: stacked ordered densities with `quantile_lines = TRUE`), `ggbeeswarm` (GPL-3.0-or-later: deterministic `geom_quasirandom()`), `tidyplots` (MIT: physical-mm life-science grammar), `dabestr` (Apache-2.0: Gardner-Altman & Cumming bootstrap effect-size estimation plots; fix RNG seed).
- **Bayesian & regression inference**: `bayesplot` (GPL-3.0-or-later: `ppc_*` posterior predictive checks, MCMC trace/rank/R-hat diagnostics), `marginaleffects` (GPL-3.0-or-later: `plot_predictions`, `plot_comparisons`, `plot_slopes` across 100+ R models including `lme4`/`glmmTMB`/`brms`/`coxph`), `see` (MIT) + `performance` (GPL-3.0-only) + `parameters` (GPL-3.0-only) + `effectsize` (MIT), `broom` (MIT) & `broom.mixed` (GPL-3.0-only). Always export underlying estimates to `stats.json` for contract provenance.
- **Multivariate & correlation**: `GGally` (GPL-2.0-or-later: `ggpairs`, `ggparcoord`; keep `<= 8` variables for legible manuscript fonts), `ggcorrplot` (GPL-2.0-only; override default red-blue with `scico::vik`), `corrr` (MIT), `ggExtra` (MIT; wrap `ggMarginal` gtables via `patchwork::wrap_elements()`).

### 4. Medicine, Clinical Trials, Oncology & Epidemiology (`clinical_oncology` — 10 CRAN packages)
- **`consort`** (`consort-r` adapter, MIT): data-driven CONSORT/STARD flowcharts with exact font-measured grid boxes and NEJM hairlines. Call `consort::build_grid()` inside an already-open `svglite` device with `stroke_linejoin = "miter"`.
- **`ggalluvial`** (`ggalluvial-r` adapter, GPL-3.0-only): mass-conserving laminar cohort stratification flows (`stopifnot(sum(n) == N)` enforced at runtime; includes a zero-extra-dep pure-`ggplot2` cubic-Bezier fallback). Never fabricate joint cross-tabs when only marginal counts exist.
- **`ggsurvfit`** (`ggsurvfit-r` adapter, MIT) + **`survival`** (LGPL-2.0-or-later): pure-`ggplot2` Kaplan-Meier, cumulative incidence (`ggcuminc`), aligned risk tables, confidence ribbons, and CDISC ADaM support (preferred MIT successor to `survminer`). Mandatory explicit p-values (`p = ...`, never star-only); call `ggsurvfit_build()` before `patchwork` assembly.
- **`forestploter`** (`forestploter-r` adapter, MIT) & **`forestplot`** (`forestplot-r` adapter, GPL-2.0-only): multi-column table-integrated clinical/meta-analysis forest plots. Prefer `forestploter-r` for new MIT workflows; measure width via `grid::convertWidth` before opening `svglite` so CI text never clips.
- **Clinical prediction & diagnostic utility**: `dcurves` (MIT: Vickers & Elkin Decision Curve Analysis with Treat All / Treat None reference lines), `pROC` (GPL-3.0-or-later: DeLong AUC tests & CI bands), `plotROC` (MIT), `riskRegression` (GPL-2.0-or-later: time-dependent ROC/AUC, Brier score, censored survival calibration).

### 5. Genomics, Multi-Omics, Single-Cell & Functional Biology (`genomics_omics` — 19 CRAN/Bioconductor packages)
- **Heatmaps, Circos & somatic oncology**: `ComplexHeatmap` (`complexheatmap` adapter, Bioconductor MIT; stop on unmatched IDs, set `use_raster = TRUE` for `> 5,000` rows), `tidyHeatmap` (CRAN GPL-3.0-only), `circlize` (CRAN MIT; reserve circular layouts strictly for cyclic/genomic or chordal topologies), `maftools` (`maftools` adapter, Bioconductor MIT; record analytical parameters because it transforms MAF data).
- **Genomic tracks & karyotypes**: `plotgardener` (`plotgardener-r` adapter, Bioconductor MIT: coordinate-exact Hi-C contact maps, BigWig/ChIP/ATAC tracks, gene models, GWAS locus zoom; disable `pageGuide = FALSE` on export), `Gviz` (Bioconductor Artistic-2.0), `karyoploteR` (Bioconductor Artistic-2.0), `gggenes` (CRAN GPL-2.0-only: directional gene arrow & synteny maps).
- **Differential omics, GWAS & motifs**: `EnhancedVolcano` (Bioconductor GPL-3.0-only; cap exact `p == 0`), `ggmanh` (Bioconductor MIT; pair with `ggrastr`), `ggseqlogo` (CRAN LGPL-2.0-or-later: pure-vector DNA/RNA/protein & deep-learning motif saliency logos; label `bits` vs `prob`).
- **Single-cell & functional enrichment**: `dittoSeq` (Bioconductor MIT: colorblind-safe by default for Seurat/SCE; set `do.raster = TRUE` above 5,000 cells), `SCpubr` (CRAN GPL-3.0-only), `scater` (Bioconductor GPL-3.0-only), `clusterProfiler` & `enrichplot` (Bioconductor Artistic-2.0: `gseaplot2`, dotplots, ridgeplots, `cnetplot`, `emapplot`; log gene-set DB version & FDR method).
- **Set intersections**: `ComplexUpset` (`complexupset` adapter, CRAN MIT — always prefer for `>= 4` sets; coerce membership columns to logical explicitly), `eulerr` (CRAN MIT — check `fit$stress` and `fit$diagError <= 0.05`), `ggVennDiagram` (CRAN GPL-3.0-only — strictly `2–3` sets only).

### 6. Phylogenetics, Evolution & Sequence Alignments (`phylogenetics_bio` — 3 Bioconductor packages)
- **`ggtree`** (`ggtree-r` adapter, Artistic-2.0): grammar-of-graphics rectangular, circular, slanted, and time-scaled phylogenies with bootstrap/clade annotations; expand `xlim`/`hexpand` so tip labels never clip.
- **`ggtreeExtra`** (GPL-3.0-or-later): aligned outer data rings (heatmaps, barplots, presence/absence tiles) around circular/fan/rectangular trees; separate rings cleanly via `ggnewscale::new_scale_fill()`.
- **`ggmsa`** (Artistic-2.0): publication DNA/RNA/protein multiple sequence alignments with consensus logos and conservation bars composable with `ggtree`.

### 7. Mathematics, Physics, Networks & Spatial/Field Visualization (`math_physics_networks` — 13 CRAN packages)
- **Graphs, networks & computational DAGs**: `ggraph` (`ggraph-r` adapter, MIT) + `tidygraph` (MIT) + `igraph` (GPL-2.0-or-later) for biological/regulatory networks, hierarchical trees, circular edge-bundling, hive/arc plots, and neural DAGs. Always fix `set.seed()` before force-directed layouts or choose deterministic `stress`/`sugiyama` layouts.
- **Fields, PDEs, contours & math typography**: `metR` (GPL-3.0-only: `geom_contour_fill`, `geom_text_contour`, `geom_arrow` vector/quiver fields, `geom_streamline` phase portraits), `isoband` (MIT), `latex2exp` (MIT: `TeX()` plotmath translation; prefer native Unicode `±`, `≥`, `α`, `λ` when strict Liberation Sans/Arial embedding is audited).
- **High-dimensional density, simplex & spatial**: `ggdensity` (MIT: interpretable 50%/80%/95%/99% 2D HDR contours on latent embeddings and posteriors), `ggpointdensity` (GPL-3.0-or-later; wrap with `ggrastr` above 10k points), `ggtern` (GPL-2.0-only: ternary/simplex phase diagrams; isolate in its own subprocess because it masks `ggplot2` methods), `sf` (MIT) + `ggspatial` (GPL-3.0-only: cartographic CRS maps, scale bars, spatial transcriptomics polygons), `treemapify` (GPL-3.0-or-later), `rayshader` (GPL-3.0-only: reserve 3D surfaces strictly for true terrain/loss-landscape topology, never bar/pie charts).

### 8. Machine Learning, Deep Learning, XAI & Causal Inference (`ml_dl_interpretability` — 7 CRAN packages)
- **`shapviz`** (`shapviz-r` adapter, GPL-2.0-or-later): publication SHAP beeswarm (`sv_importance`), `sv_waterfall`, `sv_force`, and `sv_dependence` directly from exported numeric SHAP + feature TSV/CSV matrices (zero runtime dependency on Python `shap` or PyTorch/XGBoost).
- **`ggdag`** (MIT): formal causal DAGs with d-separation, adjustment sets, and collider highlighting; supply explicit `coords = list(x=..., y=...)` for manuscript layouts.
- **`DALEX`** (GPL-2.0-or-later): model-agnostic PDP/ALE/ICE profiles, breakdown plots, and fairness diagnostics.
- **`probably`** (MIT) & **`yardstick`** (MIT): probability calibration/reliability curves (`cal_plot_breaks`/`windowed`/`logistic` with 45° identity line + rug), ROC, Precision-Recall, gain/lift, and confusion matrices.
- **`DiagrammeR`** & **`DiagrammeRsvg`** (MIT): Graphviz DOT / Mermaid neural-architecture graphs exported to vector SVG via headless V8 (prefer `ggraph-r` or `drawio-vector` when clean manual layout control is needed).

### 9. Publication Tables & Inline Sparklines (`publication_tables` — 4 CRAN packages)
- **`gt`** + **`gtsummary`** + **`gtExtras`** (`gt-table-r` adapter, MIT): booktabs journal tables, clinical Table 1 demographics (`tbl_summary` with exact `n (%)`, `mean ± SD` vs `median (IQR)`), multivariable Cox/regression tables (`tbl_regression`), and embedded inline SVG sparklines, densities, and CI bars. Avoid rainbow/spreadsheet shading.
- **`modelsummary`** (GPL-3.0-only): side-by-side multi-model comparison tables and `modelplot()` coefficient charts across 100+ R model classes.

### Universal `ggplot2-r` Declarative Templates & Custom Scripts
`scifig.adapters.ggplot2_r` runs either custom publication R scripts (`inputs.script`) or **10 built-in declarative templates** (`lollipop-dumbbell`, `raincloud`, `ridgeline`, `calibration-curve`, `causal-dag`, `contour-field`, `volcano-r`, `decision-curve-analysis`, `single-cell-umap`, `scaling-law`), automatically materializing `scifig_theme.R` and `tokens.json`.

---

## Pure-Vector SVG Composition (`svg-compose`) vs Fignimble

- **Pure-Vector SVG Plate (`scifig compose` / `svg-compose`)**: use when combining heterogeneous transparent SVGs from **R `svglite`**, **Matplotlib**, and **editable vector schematics / 2D orthographic icons** into one publication plate. Runs pure stdlib XML normalization (ID namespacing, `.svglite` CSS scoping, `polyline` `fill:none`, CSS `light-dark()`/`var(--)` resolution, transparent nested SVGs), exports standalone constitutive modules, writes `geometry_manifest()` (`<= 1.5 pt` alignment), and exports PDF (`cairosvg` -> `rsvg-convert` -> `pymupdf`) + high-DPI PNG (`resvg_py` -> `rsvg-convert` -> `cairosvg` + `pHYs` DPI).
- **Fignimble (`fignimble`)**: preferred when composing Python-native Matplotlib `Axes` panels alongside imported PDF/SVG/Bioicons assets at exact mm coordinates (`docs/FIGNIMBLE_INTEGRATION.md`).

---

## Python Core & Optional Specialized Backends

### Matplotlib Core (`scifig.plots`, `--backend python`)
Use for zero-R CLI templates, Fignimble-native `Axes`/`SubplotSpec` panels, microscopy/image overlays, and Python-native pipelines: experimental biology (column scatter, beeswarm, SuperPlot, estimation, box/violin, paired, XY kinetics, 4PL/3PL dose-response), clinical/oncology (KM + risk table, simple forest, Bland-Altman, RECIST waterfall/swimmer/spider, proportions CI, ROC/PR/calibration), and tabular genomics (volcano, MA, Manhattan with `> 5,000` point rasterization, QQ with $\lambda_{\mathrm{GC}}$, PCA/scree, SBS96 mutational spectrum, enrichment dotplot).

### `pyCirclize` (MIT, optional `[circos]`)
Use for Matplotlib-compatible Circos genomic views, chord diagrams, circular tracks, comparative genomics, and circular phylogenies. Return its `Figure` directly into `finalize_figure` or compose at target physical size via Fignimble / `svg-compose`.

### `pyGenomeTracks` (GPL-3.0, external CLI)
Use when a Python CLI genome-browser/locus view (BigWig, BED/GTF, bedGraph, arcs, Hi-C) is required. Generates versioned `tracks.ini`, region, command, and input hashes. Keep isolated (pins older Matplotlib; GPL-3.0 external boundary). For R-native coordinate-exact Hi-C/tracks, prefer `plotgardener-r` (MIT).

### Editable Vector Schematics (`drawio-vector`)
Generates uncompressed `.drawio` XML from explicit `nodes + edges` plus an SVG preview for manually editable mechanism, cohort, or architecture diagrams. Arrows declare explicit semantics (causal, temporal, data flow, association, activation/inhibition, illustrative); `ILLUSTRATION` uses a dashed boundary redundantly. Optional local `drawio` CLI export is never installed silently.

### Optional Workflow Metro Adapter (`nf-metro`, MIT)
Optional external CLI adapter (`scifig.adapters.nf_metro`, extra `[metro]`) for Mermaid `.mmd` multi-track workflow diagrams; `NfMetroPanelAdapter` sanitizes CSS `light-dark()`/`var(--)` and strips watermarks/halos when embedding into `scifig.compose`.

### Icons & Biological Assets: BioCartoon, Bioicons & Built-in 2D Orthographic Icons
Asset providers, **not plot renderers**:
- **Built-in 2D Orthographic Icons (`scifig.compose.icons`, MIT)**: 12 clean-room `40x40` thin-line scientific icons (`brain_cns`, `ffpe_cassette_2d`, `dna_tube`, `acgh_slide`, `sequencer`, `who_report`, `biologist_review`, `neural_net`, `flask_assay`, `vector_plus`, `chevron_right`, `thin_arrow`) with optical `ink_bbox` centering for anchor-snapped schematics.
- **BioCartoon & Bioicons**: search BioCartoon upstream first (`biocartoon search "term" --icons --no-sql --json`) before drawing standard biological objects (cells, organelles, DNA, proteins, anatomy); visually inspect candidates, harmonize line weight/palette, preserve editable SVG, and record per-icon author/credit/license/SHA-256 via `scifig assets biocartoon-acquire` / `biocartoon-register` / `register_bioicon`. Load registered SVGs into `CompositeCanvas` via `load_registered_asset_icon()`.

### Animated Talks (`manimble`) & 3D Molecular/Cellular (`viz-bio-cell-mol`)
- **`manimble`** (BSD-2-Clause, external): animated Python / Manim Slides talks; `manimbler` converts packaged `.manimble` archives to MP4/PDF/HTML only (PPTX export belongs to the macOS app). See `docs/MANIMBLE_HEADLESS_AND_SWARM_PLAYBOOK.md`.
- **`viz-bio-cell-mol`** (`blender-biomedical`): delegate true 3D molecular, cellular, or reaction-diffusion visualizations while preserving DATA / MODEL / ILLUSTRATION separation.
