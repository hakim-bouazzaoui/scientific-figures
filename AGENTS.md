# AGENTS.md

Authoritative engineering and scientific-integrity guide for any LLM agent or coding assistant working in `scientific-figures` (`scifig`).

---

## 1. Mission and Decision Priority

`scientific-figures` (`scifig`) separates **statistical inference**, **scientific figure contracts**, **cross-backend design tokens**, **plotting primitives and external R/CLI adapters**, **multi-panel composition** (Pure-Vector SVG Plate + Fignimble), and **automated layout/editorial/parity/provenance auditing** so visual restyling or medium adaptation never alters quantitative results.

Resolve conflicts in this strict priority order:

1. **Scientific truth and fidelity to supplied data** (zero fabricated values, sample sizes, significance, exclusions, mechanisms, or clinical outcomes).
2. **Reproducibility and provenance** (`stats.json` hashes, Figure Contracts, frozen paper palettes, manifest SHA-256 locks, R environment snapshots, explicit random seeds).
3. **Interpretability at final physical size** (readable type in mm/pt, zero overlapping labels, zero clipped annotations).
4. **Statistical and visual honesty** (explicit error-bar definitions, biological vs technical experimental units, zero misleading axis truncation).
5. **Verified target-journal or target-medium requirements**.
6. **Editorial visual quality** (restrained 2-hue + neutral ink hierarchy, cohesive palette, purposeful whitespace, zero LLM visual tics).
7. **Implementation convenience**.

---

## 2. Repository Map and Critical Invariants

```text
scientific-figures/
├── AGENTS.md                               # Canonical instructions for coding agents (this file)
├── skills/
│   ├── scientific-figures/SKILL.md         # Provider-neutral agent skill mirror
│   ├── scifig-tdd/SKILL.md                 # Red -> Green -> Refactor TDD playbook
│   ├── scifig-codebase-analysis/SKILL.md   # 6-Surface Ripple Checklist & invariant map
│   └── scifig-safe-refactoring/SKILL.md    # Strangler extraction & backward-compatibility playbook
├── assets/
│   ├── render_registry.json                # Authoritative 23-renderer routing registry
│   └── r_packages_registry.json            # 101 CRAN/Bioconductor-verified R packages across 9 domains
├── r/
│   └── scifig_theme.R                      # Clean-room R theme, StyleTokens loader, svglite/ragg helpers
├── schemas/                                # JSON Schema Draft 2020-12 definitions
│   ├── compose-spec.schema.json            # Pure-vector multi-backend compose.yaml schema
│   ├── figure-contract.schema.json
│   ├── figure-manifest.schema.json
│   ├── paper-palette.schema.json
│   ├── render-spec.schema.json
│   ├── stats-result.schema.json
│   └── style-tokens.schema.json            # Cross-backend StyleTokens bridge schema
├── scripts/
│   └── sync_resources.py                   # Atomic sync & --check verifier for src/scifig/resources/
├── styles/                                 # House, medium, and domain style YAML presets
│   ├── house-figures4papers.yaml
│   ├── domain/biomedical.yaml
│   └── medium/{manuscript,slides,poster,web}.yaml
├── templates/catalog.json                  # Reusable template catalog (ready, adapter-ready, scaffold-only)
├── src/scifig/
│   ├── __init__.py                         # Top-level public API exports
│   ├── main_cli.py / cli.py                # Core CLI (`plan`, `route`, `r`, `compose`, `render`, `audit`, `manifest`, ...)
│   ├── stats_cli.py                        # Autonomous CLI for `scifig stats ...` (lazy backend imports)
│   ├── orchestration_cli.py                # `set`, `derive`, `journal`, `assets` subcommands
│   ├── tokens.py                           # Zero-Matplotlib single-source StyleTokens + Matplotlib/R/vector bridges
│   ├── r/                                  # External Rscript ecosystem (zero rpy2, zero silent installs)
│   │   ├── __init__.py
│   │   ├── packages.py                     # Registry loader, tier/domain filter, read-only install-plan generator
│   │   ├── runtime.py                      # Rscript, renv, Cairo/SVG, font, and installed-package probe
│   │   ├── runner.py                       # Safe subprocess Rscript executor (`run_r_script`, `RRunResult`)
│   │   ├── bridge.py                       # `materialize_r_theme`, `write_r_context`, `capture_r_environment`
│   │   └── cli.py                          # `scifig r doctor|catalog|install-plan|init-theme|env-snapshot`
│   ├── compose/                            # Pure-Vector Multi-Backend SVG Plate compositor
│   │   ├── __init__.py
│   │   ├── svg_dom.py                      # Stdlib SVG DOM sanitizer (`light-dark()`, `var(--)`, IDs, `.svglite` CSS, polylines)
│   │   ├── adapters.py                     # `RSvgLitePanelAdapter`, `NfMetroPanelAdapter`, `MatplotlibPanelAdapter`, `RawSvgPanelAdapter`
│   │   ├── icons.py                        # 12 built-in 40x40 2D orthographic icons (`ink_bbox`) + registered asset bridge
│   │   ├── anchors.py                      # `slot_manifest`, `station_snap`, `text_edge`, `metro_station_placement`
│   │   ├── canvas.py                       # `CompositeCanvas` (96-DPI px / 72-DPI pt parity, standalone modules, `geometry_manifest`)
│   │   ├── export.py                       # Lazy `cairosvg`/`rsvg-convert`/`pymupdf` PDF + `resvg_py` PNG + pHYs DPI + QC
│   │   ├── spec.py                         # `compose.yaml` schema validator & builder
│   │   └── cli.py                          # `scifig compose build|inspect-anchors`
│   ├── qc/                                 # Modular rendered-output, editorial, parity & contract QC package
│   │   ├── __init__.py                     # Exact legacy + new re-exports
│   │   ├── common.py                       # Findings, SHA-256 locks, SVG transform/CSS parsing
│   │   ├── raster.py                       # DPI/pHYs, transparency, blank/dynamic-range checks
│   │   ├── pdf.py                          # Embedded fonts, replacement glyphs, word collisions, editorial hook
│   │   ├── svg.py                          # XML, viewBox, CSS portability, duplicate IDs, occlusion, `.svglite` CSS, metadata
│   │   ├── journal.py                      # Verified journal profile compliance
│   │   ├── color.py                        # Contrast ratio & CIELAB Delta-E screening
│   │   ├── contracts.py                    # Accessibility & statistical integrity contract checks
│   │   ├── editorial.py                    # Always-on text hygiene + opt-in `--editorial` anti-LLM-tic rules
│   │   ├── parity.py                       # Cross-format SVG/PDF/PNG dimension, text recall, and pixel MAE parity
│   │   └── dispatch.py                     # `audit_outputs(..., editorial=False, check_parity=False)`
│   ├── stats/                              # Lazy biostatistics engine & `stats.json` schema I/O
│   │   ├── agreement.py                    # Bland-Altman, Cohen's kappa, Shrout & Fleiss ICC(1,1)..ICC(3,k)
│   │   ├── categorical.py                  # Fisher exact, chi-square (+ Cramer's V), McNemar
│   │   ├── compare.py                      # 2-group, paired, omnibus, post-hoc, multiplicity corrections
│   │   ├── correlation.py                  # Pearson (Fisher-z CI), Spearman
│   │   ├── descriptive.py                  # Mean, median, SD, SEM, IQR, CI95, Wilson/Clopper-Pearson CI
│   │   ├── effects.py                      # Cohen's d, Hedges' g/j, Glass delta, Cliff delta, OR/RR/RD, bootstrap CI
│   │   ├── pharmacology.py                 # 4PL & 3PL Hill dose-response (IC50/EC50, pIC50, R^2)
│   │   ├── regression.py                   # OLS, logistic regression; raises MixedModelImportRequiredError on LMM/GLMM
│   │   ├── survival.py                     # Kaplan-Meier (Greenwood/log-log CI), log-rank, Cox PH
│   │   └── schema.py                       # `validate_stats_result`, `import_external_stats`, `write_stats_result`
│   ├── plots/                              # Modular zero-pyplot Matplotlib primitives (Fignimble-safe)
│   │   ├── core.py                         # `subdivide_axes`, `make_grouped_bar`, `make_scatter`, `make_trend`, `make_heatmap`
│   │   ├── annotations.py                  # `format_pvalue` (Nature/NEJM rules), `add_stat_brackets`
│   │   ├── experimental.py                 # Column scatter, summary errorbar, bar+points, box, violin, paired, grouped scatter, SuperPlot, estimation, XY kinetics, dose-response
│   │   ├── clinical.py                     # Kaplan-Meier (+ risk table), forest, Bland-Altman, waterfall, swimmer, spider, proportions CI
│   │   └── genomics.py                     # Volcano, MA, Manhattan, QQ (lambda_GC), PCA/scree, SBS96 mutational spectrum, enrichment dotplot
│   ├── adapters/                           # 23 planning/execution adapters (Python, R, CLI, vector, compose, 3D)
│   ├── fignimble_*.py                      # Isolated headless Fignimble runner, journal presets, proportional resizer
│   ├── contract.py / palette.py / journal.py / layout.py / export.py / manifest.py / derivatives.py
│   ├── assets.py / biocartoon_cli.py       # Per-asset provenance manifests & BioCartoon upstream CLI bridge
│   └── resources/                          # Wheel-packaged mirror of schemas, registries, styles, catalog, and r/scifig_theme.R
├── examples/showcase/                      # 12-panel Fignimble + Bioicons + pyCirclize + genomics + stats reference showcase
├── references/                             # Domain, editorial, style, multipanel, critique, and biostatistics rules
├── docs/                                   # Architecture, CLI, Fignimble, QC, licenses, BioCartoon/Manimble guides
└── tests/ & e2e_tests/                     # Unit tests and Tier 1-4 E2E scientific verification suites
```

### Repo-Level vs Wheel-Packaged Resource Mirror Invariant
Repo-root canonical assets are mirrored into `src/scifig/resources/` so installed wheels carry identical schemas, registries, styles, templates, and R themes without depending on a source checkout:
- `assets/render_registry.json` -> `src/scifig/resources/render_registry.json`
- `assets/r_packages_registry.json` -> `src/scifig/resources/r_packages_registry.json`
- `schemas/*.json` (incl. `style-tokens.schema.json`, `compose-spec.schema.json`) -> `src/scifig/resources/<name>.json`
- `styles/**/*.yaml` -> `src/scifig/resources/...`
- `templates/catalog.json` -> `src/scifig/resources/template_catalog.json`
- `r/*.R` (`r/scifig_theme.R`) -> `src/scifig/resources/r/<name>.R`

After editing any canonical resource above, run `python3 scripts/sync_resources.py` and verify parity with `python3 scripts/sync_resources.py --check` and `.venv/bin/pytest -q tests/test_resources_sync.py`.

### Provider Neutrality
Canonical project state belongs strictly under `.scifig/`:

```text
.scifig/
  project.yaml
  paper-palette.yaml / paper-palette.yaml.lock.json
  datasets.json / figure-set.json / eln-figure-provenance.json
  journals/<journal>.json
  assets/{bioicons.json,biocartoon.json}
  figures/<figure_id>/{contract.yaml,render.yaml,geometry.json,manifest.json,audit.json,text-artifacts.json,stats.json}
```

Never store canonical project state under `.codex/`, `.claude/`, `.gemini/`, or another agent-specific directory.

---

## 3. Dependency and Installation Policy

Core `scifig` installs only `jsonschema`, `matplotlib`, `numpy`, and `PyYAML`. Analytical, QC, vector-composition, pipeline, presentation, and R backends are **optional**, lazily imported inside functions, and **must never be installed silently behind the user's back (`CR-03`)**:

- **QC (`[qc]`)**: `Pillow>=10`, `PyMuPDF>=1.24`
- **Biostatistics (`[stats]`)**: `scipy>=1.13`, `statsmodels>=0.14`
- **Survival (`[survival]`)**: `lifelines>=0.29`
- **Pure-Vector SVG Export (`[compose]`)**: `cairosvg>=2.7`, `resvg-py>=0.2`, `Pillow>=10` (falls back gracefully to `rsvg-convert` / `PyMuPDF` when installed)
- **Pipeline Metro Maps (`[metro]`)**: `nf-metro>=3.0` (MIT)
- **Grammar of Graphics in Python (`[plotnine]`)**: `plotnine>=0.13` (MIT)
- **Circular Genomics (`[circos]`)**: `pycirclize>=1.9` (MIT)
- **Slides (`[pptx]`)**: `python-pptx>=1.0` (MIT)
- **Curated 9-Tier R Ecosystem (`assets/r_packages_registry.json`, 101 CRAN/Bioconductor packages)**: executed **strictly via external `Rscript` subprocesses** (`scifig.r.runner`). **Never import `rpy2`**, never vendor upstream R/GPL/Artistic code (`CR-01`), and never run `install.packages()` or `BiocManager::install()` automatically—emit read-only install scripts via `scifig r install-plan` instead.
- **External CLIs & desktop tools**: `fignimble`, `pygenometracks` (GPL-3.0), `biocartoon>=0.4.3`, `manimbler`, `drawio`, and `viz-bio-cell-mol` are resolved via adapters/CLI bridges and reported in `dependency_findings()` rather than auto-installed.

---

## 4. Renderer and Asset Routing Matrix

Inspect `assets/render_registry.json`, `assets/r_packages_registry.json`, and `references/domain-renderers.md`, or run `scifig route <figure_type> [--backend auto|r|python]`. Never force every scientific object into Matplotlib alone.

### Smart R-vs-Matplotlib Policy (`--backend auto|r|python`)
- **`--backend auto` (default)**: preserves 100% of historical defaults (`matplotlib` for core/biomedical templates, `fignimble` for `multipanel`, `drawio-vector` for `workflow`) while routing newly specialized figure types directly to their best R or `svg-compose` backend.
- **`--backend r`** (or `preferred_backend: r` in `.scifig/project.yaml`): routes overlapping quantitative, clinical, genomic, and ML figure types to R (preferring specialized R adapters such as `ggsurvfit-r`, `forestploter-r`, `complexheatmap` over generic `ggplot2-r` when both match).
- **`--backend python`**: prefers Python/Matplotlib/Fignimble/pyCirclize candidates for zero-R workflows, native Fignimble `Axes`, and microscopy/image overlays.

| Scientific task / `figure_type` | Route ID | Implementation / Adapter | Formats | Notes |
|---|---|---|---|---|
| Experimental biology (box, violin, column-scatter, summary-errorbar, bar-points, paired-change, grouped-scatter, superplot, estimation-plot, xy-kinetics, dose-response) | `matplotlib` | `scifig.plots.experimental` / `matplotlib_template` | `pdf`, `svg`, `png` | Zero-R default; consumes optional `stats.json`; Fignimble-safe `Axes`/`FigureBase`. Also supports `--backend r` (`ggplot2-r`). |
| Clinical / trial endpoints (kaplan-meier, forest-simple, bland-altman, waterfall, swimmer, spider-trajectory, proportions-ci, roc, pr, calibration) | `matplotlib` | `scifig.plots.clinical` / `matplotlib_template` | `pdf`, `svg`, `png` | Mandatory explicit p-values in survival and oncology. Supports `--backend r` (`ggsurvfit-r`, `forestploter-r`, `ggplot2-r`). |
| Tabular differential omics, GWAS, PCA, SBS96, pathways (volcano, ma-plot, manhattan, qq-plot, pca-variance, mutational-spectrum, enrichment-dotplot) | `matplotlib` | `scifig.plots.genomics` / `matplotlib_template` | `pdf`, `svg`, `png` | Explicit `NA` vs `0` hygiene; dense GWAS scatter rasterized above `5000` points. Supports `--backend r`. |
| Universal R grammar-of-graphics & extensions (raincloud, slab-interval, posterior-distribution, ridgeline, lollipop-dumbbell, cohort-summary, marginal-effects, decision-curve-analysis, causal-dag, contour-field, vector-field, streamlines, phase-portrait, hdr-2d-density, volcano-r, single-cell-umap, single-cell-dotplot, gsea-plot, gene-arrow-map, sequence-logo, scaling-law, calibration-curve, patchwork-composite, multipanel-r, faceted-ggplot, r-script) | `ggplot2-r` | `scifig.adapters.ggplot2_r` | `svg`, `pdf`, `png` | External `Rscript` + `scifig_theme.R` + `tokens.json`; supports custom scripts (`inputs.script`) and 10 declarative templates; `svglite` / `ragg` / `cairo_pdf`. |
| Clinical trial CONSORT / STARD cohort flowcharts | `consort-r` | `scifig.adapters.consort_r` | `svg`, `pdf`, `png` | External R `consort` (MIT); enforces `svglite`-open-first font measurement and crisp miter linejoins. |
| Mass-conserving cohort alluvial / Sankey stratification flows | `ggalluvial-r` | `scifig.adapters.ggalluvial_r` | `svg`, `pdf`, `png` | External R `ggalluvial` (GPL-3.0) with runtime `stopifnot` conservation check + pure-`ggplot2` cubic-Bezier fallback. |
| Modern Kaplan-Meier, competing risks (`ggcuminc`) & aligned risk tables | `ggsurvfit-r` | `scifig.adapters.ggsurvfit_r` | `svg`, `pdf`, `png` | External R `ggsurvfit` (MIT) + `survival`; enforces SII-06 mandatory explicit p-values (rejects star-only notation). |
| Multi-column clinical & meta-analysis forest tables | `forestploter-r` | `scifig.adapters.forestploter_r` | `svg`, `pdf`, `png` | Modern MIT grid-based R forest tables; R candidate for `forest-simple`, `forest-table`, `meta-analysis-table`. |
| Networks, regulatory pathways, hive/arc plots & computational DAGs | `ggraph-r` | `scifig.adapters.ggraph_r` | `svg`, `pdf`, `png` | External R `ggraph` + `tidygraph` (MIT) with seeded/deterministic layouts (`stress`, `sugiyama`). |
| ML/DL SHAP interpretability (beeswarm, waterfall, force, dependence, importance) | `shapviz-r` | `scifig.adapters.shapviz_r` | `svg`, `pdf`, `png` | External R `shapviz` consuming numeric SHAP + feature TSV/CSV matrices directly without training-framework deps. |
| Phylogenetic trees, cladograms & multi-ring omics annotations | `ggtree-r` | `scifig.adapters.ggtree_r` | `svg`, `pdf`, `png` | External Bioconductor `ggtree` (Artistic-2.0) + `ggtreeExtra`; expands xlim so tip labels never clip. |
| Coordinate-exact Hi-C contact maps, BigWig tracks & GWAS locus zooms | `plotgardener-r` | `scifig.adapters.plotgardener_r` | `svg`, `pdf`, `png` | External Bioconductor `plotgardener` (MIT); exact physical inches/cm coordinates; disables `pageGuide` on export. |
| Publication Table 1 demographics, regression tables & inline sparklines | `gt-table-r` | `scifig.adapters.gt_table_r` | `html`, `pdf`, `png`, `svg` | External R `gt` + `gtsummary` + `gtExtras` (MIT); booktabs horizontal rules, explicit `n (%)` / `mean ± SD` / `median (IQR)`. |
| Pure-vector multi-backend SVG plates (R `svglite` + Matplotlib + editable SVG/2D icons) | `svg-compose` | `scifig.adapters.svg_compose` / `scifig.compose` | `svg`, `pdf`, `png` | Declarative `compose.yaml` compositor (`scifig compose build`); DOM CSS/ID sanitization, anchor-snapped icons, standalone module export, `geometry_manifest`. |
| Manuscript multi-panel & mixed-media composites (Python-native) | `fignimble` | `scifig.adapters.fignimble` / `examples/showcase/` | `pdf`, `svg`, `png`, `tiff` | Preferred for native Matplotlib `Axes` + external PDF/SVG/Bioicons composites at exact mm coordinates. |
| Circular genomes, chords, SV links, circular phylogenies | `pycirclize` | `scifig.adapters.pycirclize` | `pdf`, `svg`, `png` | Render at target physical size (for example `assets/circos.pdf`) and compose via Fignimble `fig.image` or `svg-compose`. |
| Genome browser / BigWig / BED / Hi-C / locus tracks (Python CLI) | `pygenometracks` | `scifig.adapters.pygenometracks` | `pdf`, `svg`, `png` | Generates versioned `tracks.ini` + command manifest. External GPL-3.0 CLI (pins older Matplotlib; keep isolated). |
| Annotated multi-omic heatmaps & oncoprints | `complexheatmap` | `scifig.adapters.complexheatmap` | `pdf`, `svg`, `png` | External R/Bioconductor (MIT). Stops rather than silently dropping unmatched sample/feature IDs. |
| MAF somatic cancer genomics & mutational signatures | `maftools` | `scifig.adapters.maftools` | `pdf`, `png` | External R/Bioconductor analysis + plotting (MIT); record analytical functions and parameters. |
| Complex set intersections | `complexupset` | `scifig.adapters.complexupset` | `pdf`, `svg`, `png` | External R/ggplot (MIT). Prefer over multi-set Venn diagrams (`>= 4` sets). |
| Classic multi-CI table-integrated meta-analysis forest plots | `forestplot-r` | `scifig.adapters.forestplot_r` | `pdf`, `svg`, `png` | External GPL-2.0 R package. Prefer `forestploter-r` (MIT) for modern multi-column tables or `make_forest_plot` in Matplotlib. |
| Editable mechanism, cohort, or architecture topology | `drawio-vector` | `scifig.adapters.drawio_vector` | `drawio`, `svg`, `pdf`, `png` | Writes uncompressed `.drawio` XML from `nodes` + `edges` + SVG preview. |
| Optional multi-track Mermaid workflow metro maps | `nf-metro` | `scifig.adapters.nf_metro` | `svg`, `pdf`, `png` | Optional external MIT CLI (`[metro]`); `NfMetroPanelAdapter` resolves `light-dark()` CSS and strips watermarks on import. |
| Biological icons & schematic pictograms | BioCartoon / Bioicons / Built-in 2D Icons | `biocartoon` CLI + `scifig assets` + `scifig.compose.icons` | `svg`, `png` | **Asset providers, not plot renderers.** Search BioCartoon first or use the 12 built-in 2D orthographic icons; verify per-icon license/credit and SHA-256 provenance. |
| Animated Python / Manim Slides talks | `manimble` | `scifig.adapters.manimble_slides` | `pptx`, `pdf`, `mp4`, `html` | Deck handoff or `manimbler --convert` on packaged `.manimble` (MP4/PDF/HTML only; never PPTX via CLI). Follow `docs/MANIMBLE_HEADLESS_AND_SWARM_PLAYBOOK.md`. |
| Molecular / cellular 3D and physical simulations | `blender-biomedical` | `scifig.adapters.viz_bio_cell_mol` | `png`, `mp4`, `webm` | Delegates to `viz-bio-cell-mol` preserving DATA/MODEL/ILLUSTRATION separation. |

---

## 5. Biostatistics Engine (`scifig stats`) and the Seven Integrity Invariants

Consult `references/biomedical-stats.md` for full method guidance. Always keep statistical computation decoupled from figure rendering: compute once into a schema-validated `stats.json` (`schemas/stats-result.schema.json`), then feed `stats.json` to plotting functions, `scifig audit`, and `scifig manifest`.

### Discovering and Running `scifig stats`

```bash
scifig stats list-methods

# Core analyses -> write schema-validated stats.json
scifig stats describe cohort.tsv --group arm --value score --out stats.json
scifig stats compare cohort.tsv --method welch_t --group arm --value score --out stats.json
scifig stats compare cohort.tsv --method anova --posthoc dunnett --control WT --group arm --value score --out stats.json
scifig stats categorical cohort.tsv --method fisher --row arm --col response --out stats.json
scifig stats correlate cohort.tsv --method spearman --x expr_a --y expr_b --out stats.json
scifig stats regress cohort.tsv --model logistic --y outcome --x arm age --out stats.json
scifig stats dose-response assay.tsv --dose conc --response viability --model 4pl --out stats.json
scifig stats survival km.tsv --method km_logrank --duration months --event event --group arm --out stats.json
scifig stats survival cox.tsv --method cox_ph --duration months --event event --covariates arm age --out stats.json
scifig stats agreement raters.tsv --method icc --icc-model "ICC(2,1)" --cols r1 r2 r3 r4 --out stats.json

# Validate internal stats.json OR import external R results (lme4, glmmTMB, DESeq2, edgeR, limma)
scifig stats validate stats.json
scifig stats validate r_lmm_summary.json --import-external --source-file cohort.tsv --out stats.json
```

### Important API Notes for Python Callers
- Every analytical backend uses SciPy / statsmodels / lifelines via lazy imports (never hand-roll statistical distributions or test approximations when `scipy`/`statsmodels`/`lifelines` exist).
- `proportion_ci(events, total, method="wilson"|"clopper_pearson")` returns a **`(ci_lower, ci_upper)` 2-tuple** (not a dict), whereas full runners (`describe`, `describe_proportions`, `compare_independent`, `compare_paired`, `compare_omnibus`, `compare_posthoc`, `fit_dose_response`, `kaplan_meier`, `logrank_test`, `cox_ph`, etc.) return schema-validated `stats-result.schema.json` dicts.
- Linear/generalized mixed models (`lme4`/`glmmTMB`) are intentionally **not** wrapped in `statsmodels.MixedLM`; calling `run_regression(..., method="lmm"|"glmm")` raises `MixedModelImportRequiredError`. Fit mixed models and bulk differential omics (`DESeq2`/`edgeR`/`limma`) in R and import via `scifig stats validate ... --import-external`.

### The Seven Mandatory Statistical Integrity Invariants

1. **Experimental unit vs technical replicates**: Never pool technical replicates as independent samples in hypothesis tests. Declare `statistics.experimental_unit` and `statistics.replicate_structure`; for nested biological/technical data, use `make_superplot` (which computes grand means, SD/SEM/CI95, and comparison brackets strictly across biological replicate summaries).
2. **Explicit uncertainty labeling**: Every error bar, whisker, or CI ribbon must explicitly declare whether it shows `SD`, `SEM`, `IQR`, `CI95`, or `range` (both in axis/legend labels and `statistics.error_bar_type` in `contract.yaml`). Never plot unlabeled error bars.
3. **No normality-gate auto-switching**: Never auto-select Student/Welch *t* vs Mann-Whitney (or ANOVA vs Kruskal-Wallis) from a normality pre-test (Shapiro-Wilk). Choose based on design/scale and set `statistics.normality_gate_used: false`.
4. **Full uncertainty and multiplicity provenance**: Preserve per-group `n`, `evaluable_n`, `missing_n`, effect size + 95% CI, raw `p_raw`, adjusted `p_adjusted`, multiple-testing method (`holm`, `bonferroni`, `fdr_bh`), alternative hypothesis, and random seed.
5. **Data-driven significance brackets only**: `add_stat_brackets` accepts only verified `stats.json` payloads or validated comparison records with finite numeric p-values in `[0, 1]`. Never hardcode decorative significance stars or unverified p-values.
6. **Nature/NEJM p-value formatting (domain-strict)**:
   - Default (`style="explicit_p"`): render explicit p-values (`p = 0.031`, `p < 0.001`).
   - **`survival` and `oncology` (`domain_context` = `survival` or `oncology`)**: **explicit p-values are mandatory**; star-only notation (`*`, `**`, `***`) is rejected by `format_pvalue`, `add_stat_brackets`, `validate_contract`, `ggsurvfit_r`, and `audit_statistics_contract`.
   - `experimental` (`domain_context="experimental"`): star notation (`ns`, `*`, `**`, `***`, `****`) is strictly opt-in via `style="stars"` or `style="both"`.
7. **Genomics & clinical numerical hygiene**:
   - Exclude explicit `NA`/`NaN` tokens cleanly and report `na_excluded_n` / `evaluable_n`; never coerce `NA` to `0` or `1`, and distinguish missing SBS96 trinucleotide channels from true `0` counts.
   - Cap exact `p == 0` / `padj == 0` at a finite documented floor (`p_zero_cap`) with a `^` marker rather than `inf`.
   - Rasterize dense GWAS/single-cell scatter clouds (`> rasterize_threshold`, default `5000`) at the `PathCollection` / `ggrastr::rasterise()` level while keeping axes, threshold lines, and gene/SNP labels editable vector artists.

---

## 6. Plotting Primitives (`scifig.plots`) and Multi-Panel Composition Rules

Every plotting function in `scifig.plots` avoids importing `matplotlib.pyplot` and operates exclusively on caller-provided `Axes`, `SubplotSpec`, or `FigureBase` targets so the exact same code works standalone (`finalize_figure`) and inside Fignimble panels (`def draw(fig):`).

### Multi-part Axes Primitives
- **`Axes`-only**: `make_grouped_bar`, `make_scatter`, `make_trend`, `make_heatmap`, `make_column_scatter`, `make_summary_errorbar`, `make_bar_with_points`, `make_box_plot`, `make_violin_plot`, `make_paired_plot`, `make_grouped_scatter`, `make_superplot`, `make_xy_kinetics`, `make_dose_response`, `make_forest_plot`, `make_bland_altman`, `make_waterfall_plot`, `make_swimmer_plot`, `make_spider_plot`, `make_proportions_plot`, `make_volcano_plot`, `make_ma_plot`, `make_manhattan_plot`, `make_qq_plot`, `make_scree_plot`, `make_mutational_spectrum`, `make_enrichment_dotplot`.
- **`AxesTarget` (`Axes`, `SubplotSpec`, or `FigureBase` via `subdivide_axes`)**: `make_kaplan_meier` (returns `{"axes", "ax_km", "ax_risk", ...}` when `show_risk_table=True`), `make_estimation_plot` (returns raw + delta-CI axes), `make_pca_plot` (splits into `(ax_pca, ax_scree)` when `show_scree=True`).

### Non-Obvious API & Visual Details (Avoid Common Mistakes)
- **`make_superplot(..., bracket_kwargs=...)`**: bracket styling keys are `tip_fraction` (NOT `tip_length`), `step_fraction`, `fontsize`, `line_width`, `star_style`, `color`.
- **`make_kaplan_meier(..., risk_table_times=..., hspace=...)`**: when composing in compact Fignimble panels (`<= 55 mm` height), set `hspace >= 0.42` and inspect the risk table (`"0"` vs `"Number at risk"`) so rows never collide.
- **`make_mutational_spectrum`**: draws 6 COSMIC class header bands at `y = 1.01..1.10` in blended coordinates (`clip_on=False`). Disable `constrained_layout` or give `top <= 0.84` headroom inside Fignimble panels so header bands are never clipped.
- **`make_qq_plot`**: `show_lambda_gc=True` formats `$\lambda_{\mathrm{GC}}$` using TeX mathtext; if auditing strict sans-serif font embedding (`Liberation Sans` / `Arial`), either render with `show_lambda_gc=False` and place Unicode `\u03bbGC = ...` text directly, or verify all embedded fonts in the audited PDF.

### Native Fignimble vs Pure-Vector SVG Plate (`scifig compose`) Rules
- **Pure-Vector SVG Plate (`scifig.compose` / `svg-compose`)**: preferred when combining heterogeneous transparent SVG panels from R `svglite`, Matplotlib, and editable vector schematics or 2D orthographic icons. Maintains 96-DPI px / 72-DPI pt coordinate parity, writes `geometry_manifest()` compatible with `audit_alignment_manifest`, exports standalone constitutive module SVGs/PDFs/PNGs, and supports anchor-snapped overlays (`slot_manifest`, `text_edge`, `station_snap`).
- **Native Fignimble (`docs/FIGNIMBLE_INTEGRATION.md`)**: preferred when composing Python-native Matplotlib `Axes` panels alongside imported PDF/SVG/Bioicons assets at exact mm coordinates:
  1. Every panel function takes a single Fignimble-managed `Figure` (`def draw(fig):`). **Never call `plt.figure()`** inside a panel module.
  2. Specify coordinates in physical **millimeters** (`x`, `y`, `w`, `h`) from top-left (`Style(font=..., size=..., linewidth=..., labels=Labels(...))`), and preserve semantic group colors via `Style(palette=...)` or a frozen paper palette.
  3. Preserve original sources: use `scifig set adapt` / `scifig journal resize` for non-destructive derivative variants rather than overwriting the canonical figure or blindly stretching panels.
  4. Set `align_axes=False` in `Style` when combining heterogeneous panels whose plot margins intentionally differ, or declare explicit alignment exemptions in `geometry.json`.

---

## 7. Visual Style, Font Embedding, Biological Assets, and Anti-LLM-Tic Discipline

### 7-Layer Style Resolution Precedence (`scifig.tokens`, Lowest to Highest)
`house` (`styles/house-figures4papers.yaml`) < `domain_profile` (`styles/domain/biomedical.yaml` via `style.domain_profile: "biomedical"`) < `medium_profile` (`manuscript`, `slides`, `poster`, `web`) < `journal_preset` < verified `journal_profile` < frozen `paper_palette` < explicit figure `exceptions` / `style_overrides` (Layer 7 `rc_overrides` always win unconditionally in `to_matplotlib_rc()`).

- `scifig.tokens` is the single source of truth for `DOMAIN_FORBIDDEN_RC_KEYS` and `TYPOGRAPHY_RC_KEYS` (zero top-level Matplotlib import) and bridges tokens to Matplotlib (`to_matplotlib_rc`), R (`write_style_tokens` + `r/scifig_theme.R`), and optional external YAML themes.
- `domain_profile: "biomedical"` applies open top/right spines, outward ticks, clean scatter alphas, and readable stroke weights **without** overriding journal dimensions, typography, or semantic palettes.
- Keep PDF/SVG fonts editable and embedded (`pdf.fonttype: 42`, `ps.fonttype: 42`, `svg.fonttype: "none"`). Wrap **both** figure creation and `finalize_figure(...)` inside `with mpl.rc_context(...):`.
- Avoid raw `$...$` TeX mathtext strings in data/axis labels when strict TrueType sans-serif font embedding (`Liberation Sans` / `Arial`) is enforced (`±`, `≥`, `−`, `λ`, `γ` glyphs exist natively in Liberation Sans).

### Hard Anti-LLM-Tic & Editorial Discipline
Read `references/house-style.md`, `references/visual-foundations.md`, `references/multipanel.md`, `references/editorial-illustration.md`, `references/visual-critique-rubric.md`, and `docs/EDITORIAL_REFERENCE_ATLAS.md`. Enforce these hard standards on every publication figure:

1. **Standalone bold panel letters only**: identify panels with clean bold panel letters (`a`, `b`, `c` or `A`, `B`, `C`) painted last on the root layer at consistent outer-grid offsets (`add_panel_label`, Fignimble `Labels`, or `CompositeCanvas`). Never attach inline banner titles like `A. Cohort Stratification` or `Panel a) Survival curve` (`panel_letter_with_title`), and never paint panel letters beneath nested `<svg>` boxes (`panel_letter_occluded`).
2. **Zero decorative divider lines**: separate panels with calibrated whitespace gutters (`gap_mm`) rather than full-width/full-height muted slate rules (`decorative_divider_line`).
3. **Zero uniform rounded card mosaics**: never wrap heterogeneous scientific workflows or results in rows/grids of identical light-filled stroked rounded cards (`uniform_rounded_cards`). Use domain-appropriate visual grammar instead.
4. **Disciplined 2-hue + neutral ink hierarchy**: anchor typography and structure in the neutral slate ink scale (`#111827`, `#1E293B`, `#475569`, `#64748B`, `#CBD5E1`) and limit semantic emphasis to at most **2 primary accent hues** unless the data's categorical/genomic semantics explicitly require an expanded palette or perceptual colormap (`scico`/`viridisLite`).
5. **Zero LLM typography tics, placeholders, or tool watermarks**: never emit em-dashes (`—`; use en-dash `–` for ranges or concise punctuation), space-padded separators (` · `, ` | `, ` -- `), ASCII arrows (`->`, `=>`, `<-`, `<->`; use Unicode `→` or vector paths), unfinished placeholders (`TBD`, `TBA`, `TODO`, `FIXME`, `PLACEHOLDER`), or external tool watermarks (`tool_watermark`) — all audited automatically by `scifig.qc`.
6. **Unified 2D orthographic thin-line icon grammar**: for clinical/lab/scientific schematics, use flat 2D orthographic icons sharing a consistent `40x40` viewBox, uniform stroke hierarchy, and exact optical `ink_bbox` centering (`scifig.compose.icons`, 12 built-in icons + `load_registered_asset_icon` bridge). Never mix 3D/isometric clip-art with flat scientific linework.
7. **R `svglite` and external SVG sanitization**:
   - Open `svglite::svglite(..., bg = "transparent", system_fonts = ...)` **before** calling `consort::build_grid()` or `cowplot::plot_grid()`, normalize single-quoted attributes, use `stroke-linejoin: miter` for Swiss/CONSORT corners, strip opaque full-canvas `<rect>` backgrounds, explicitly inject `fill: none` on `<polyline>`, scope `.svglite` CSS rules, and namespace all SVG `id`/`clip-path`/`url(#...)` references (`RSvgLitePanelAdapter` / `scifig_normalize_svg_file`).
   - Resolve non-portable CSS (`light-dark(...)`, `var(--...)`) into static light-mode hex and strip external tool watermarks before Cairo/PDF/resvg export (`scifig.compose.svg_dom`).
8. **No circular diagrams unless the biology is actually circular/recurrent**: use Sankey/alluvial flows (`ggalluvial-r`) or linear schematics for cohort stratification and sequential workflows; reserve circular coordinates (`pyCirclize`/`circlize`) for genomes, cyclic chromosomes, or bidirectional feedback cycles.
9. **Asset-first biological illustration policy** (`docs/EXTERNAL_RESOURCES_MANIMBLE_BIOCARTOON.md`, `docs/LICENSES_AND_ASSETS.md`): search BioCartoon first (`biocartoon search "term" --icons --no-sql --json`), visually inspect previews, verify SVG `<text>` hygiene and per-icon license/credit, and register SHA-256 provenance via `scifig assets biocartoon-acquire` / `biocartoon-register` / `register_bioicon`. Never assume all icons share the Bioicons website's MIT license.
10. **Mandatory visual review loop**: Never treat passing automated scripts as final proof. Always visually inspect the rendered high-DPI PNG (`view_file` or image viewer) AND run `scifig audit ... --editorial --check-parity --strict` before marking a figure complete.

---

## 8. Canonical CLI Workflows and Quality Gates

### R Ecosystem Discovery & Smart Routing
```bash
scifig r doctor --human
scifig r catalog --domain oncology --human
scifig r install-plan --tiers core clinical_oncology --out scripts/install_r_pkgs.R
scifig r init-theme --out r/scifig_theme.R
scifig r env-snapshot --out .scifig/r-environment.json

scifig route raincloud
scifig route volcano --backend r
```

### Pure-Vector Multi-Backend SVG Plate (`scifig compose`)
```bash
scifig compose inspect-anchors panels/pipeline.svg --backend auto
scifig compose build compose.yaml --out-dir results/fig1 --strict-qc --editorial-qc --check-parity
```

### Single Figure via Template + Independent `stats.json`
```bash
scifig template list --human
scifig template show column-scatter --human
scifig help template init

scifig stats compare data/cohort.csv --method welch_t --group arm --value foci_count --out .scifig/figures/fig1/stats.json
scifig template init column-scatter fig1 \
  --out-dir .scifig/figures/fig1 \
  --data data/cohort.csv \
  --stats .scifig/figures/fig1/stats.json \
  --group arm --value foci_count --ylabel "Foci / cell" \
  --claim "Treatment increases score" \
  --execute --preview

scifig audit .scifig/figures/fig1 --min-dpi 300 --editorial --check-parity --strict
scifig preview .scifig/figures/fig1 --ansi --no-open
```

### Multi-Panel Manuscript Figure (Fignimble / SVG Compose + Strict QC)
```bash
# Freeze shared manuscript colors & verify contracts
scifig palette freeze .scifig/paper-palette.yaml
scifig palette bind .scifig/paper-palette.yaml .scifig/figures/fig1/contract.yaml

# Render headless composite & inspect preflight + geometry
scifig render .scifig/figures/fig1/render.yaml --out-dir results/fig1-qc --execute

# Run strict QC (raster DPI, embedded PDF fonts, SVG portability, editorial rules, cross-format parity, stats integrity)
scifig audit results/fig1.svg results/fig1.pdf results/fig1.png \
  --contract .scifig/figures/fig1/contract.yaml \
  --stats .scifig/figures/fig1/stats.json \
  --palette .scifig/paper-palette.yaml \
  --min-dpi 300 \
  --editorial \
  --check-parity \
  --strict

# Lock SHA-256 provenance and verify zero drift before packaging or medium derivation
scifig manifest .scifig/figures/fig1/contract.yaml \
  --renderer fignimble --stats .scifig/figures/fig1/stats.json \
  --output results/fig1.pdf --output results/fig1.png \
  --write .scifig/figures/fig1/manifest.json
scifig repro-check .scifig/figures/fig1/manifest.json
scifig package .scifig/figures/fig1/contract.yaml .scifig/figures/fig1/manifest.json --out packages/fig1
scifig derive .scifig/figures/fig1/contract.yaml .scifig/figures/fig1/render.yaml --purpose slides --powerpoint --out-dir derivatives/fig1-slides
```

See `examples/showcase/` (`examples/showcase/fig_showcase.py` + `examples/showcase/build_showcase.py`) for a complete working 12-panel reference integrating Bioicons SVGs, a 4-stage alluvial Sankey, a `pyCirclize` genome Circos PDF, genomics (`manhattan`, `qq-plot`, `mutational-spectrum`, `volcano`, `pca`, `enrichment-dotplot`), and `stats.json`-driven experimental/survival (`superplot`, `dose-response`, `kaplan-meier`) panels inside Fignimble.

### QC Levels
- `draft`: valid contract/data, successful render, non-empty outputs.
- `review`: draft + `scifig audit` checks (fonts, collisions, contrast, SVG portability, `--editorial`, `--check-parity`, physical alignment `<= 1.5 pt` default, `contract_statistics`) + visual inspection of every panel.
- `final`: review + verified journal profile (with recorded source URL and access date via `scifig journal verify`), frozen paper palette snapshot, audited asset licenses, non-drifted `scifig repro-check`, and final-size inspection.

---

## 9. Clean-Room Boundaries and Verification Commands

- **Clean-room & GPL discipline**: `prism-plot`, `ggprism` (GPL-3.0), `ggpubr` (GPL-2.0), `tidyplots`, `statannotations`, `pyGenomeTracks` (GPL-3.0), `forestplot` (GPL-2.0), all 101 CRAN/Bioconductor R packages in `assets/r_packages_registry.json`, `figures4papers` (CC BY-NC 4.0), and BioCartoon app (AGPL-3.0) are design references or external subprocess/adapter boundaries only. Never copy or vendor upstream code; never import `rpy2`; maintain attribution in `docs/REFERENCE_SOURCES.md` and `docs/LICENSES_AND_ASSETS.md`.
- **Mandatory verification before completing repository changes**:

```bash
python3 scripts/sync_resources.py --check
.venv/bin/python -m compileall -q src tests examples
.venv/bin/ruff check --select F,E9 src tests e2e_tests examples
.venv/bin/pytest -q --strict-markers tests/test_resources_sync.py
.venv/bin/pytest -q --strict-markers tests/
.venv/bin/pytest -q --strict-markers e2e_tests/
```

---

## 10. Development Workflow Playbooks

Follow the three repository engineering playbooks whenever adding features, changing shared interfaces, or refactoring subsystems:

1. **Test-Driven Development — [`skills/scifig-tdd/SKILL.md`](skills/scifig-tdd/SKILL.md)**: Red -> Green -> Refactor discipline across biostatistics (`src/scifig/stats/`), Fignimble-safe Matplotlib primitives (`src/scifig/plots/`), mocked + marker-guarded (`requires_r`, `requires_nf_metro`, `requires_svg_render`) external R/CLI adapters (`src/scifig/{adapters,r,compose}/`), and paired defect/clean/immunity QC suites (`src/scifig/qc/`).
2. **Codebase Impact Analysis — [`skills/scifig-codebase-analysis/SKILL.md`](skills/scifig-codebase-analysis/SKILL.md)**: 6-Surface Ripple Checklist mapping canonical sources, wheel mirrors (`scripts/sync_resources.py`), schemas, style tokens, CLI surfaces, and Tier 3 guardrail tests before editing shared architecture.
3. **Safe Incremental Refactoring — [`skills/scifig-safe-refactoring/SKILL.md`](skills/scifig-safe-refactoring/SKILL.md)**: Strangler-package extraction with exact re-exports (e.g., `qc.py` -> `qc/`), backward-compatible routing/QC defaults, single-source constants (`scifig.tokens`), lazy optional imports, clean-room external subprocess boundaries (`CR-01`, `CR-03`), and atomic resource mirroring.
