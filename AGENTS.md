# AGENTS.md

Authoritative engineering and scientific-integrity guide for any LLM agent or coding assistant working in `scientific-figures` (`scifig`).

---

## 1. Mission and Decision Priority

`scientific-figures` (`scifig`) separates **statistical inference**, **scientific figure contracts**, **plotting primitives and external adapters**, **multi-panel composition**, and **automated layout/provenance auditing** so visual restyling or medium adaptation never alters quantitative results.

Resolve conflicts in this strict priority order:

1. **Scientific truth and fidelity to supplied data** (zero fabricated values, sample sizes, significance, exclusions, mechanisms, or clinical outcomes).
2. **Reproducibility and provenance** (`stats.json` hashes, Figure Contracts, frozen paper palettes, manifest SHA-256 locks, explicit random seeds).
3. **Interpretability at final physical size** (readable type in mm/pt, zero overlapping labels, zero clipped annotations).
4. **Statistical and visual honesty** (explicit error-bar definitions, biological vs technical experimental units, zero misleading axis truncation).
5. **Verified target-journal or target-medium requirements**.
6. **Editorial visual quality** (restrained hierarchy, cohesive palette, purposeful whitespace).
7. **Implementation convenience**.

---

## 2. Repository Map and Critical Invariants

```text
scientific-figures/
├── AGENTS.md                         # Canonical instructions for coding agents (this file)
├── skills/scientific-figures/SKILL.md# Provider-neutral agent skill mirror
├── assets/render_registry.json       # Authoritative renderer routing registry
├── schemas/                          # JSON Schema Draft 2020-12 definitions
│   ├── figure-contract.schema.json
│   ├── figure-manifest.schema.json
│   ├── paper-palette.schema.json
│   ├── render-spec.schema.json
│   └── stats-result.schema.json
├── styles/                           # House, medium, and domain style YAML presets
│   ├── house-figures4papers.yaml
│   ├── domain/biomedical.yaml
│   └── medium/{manuscript,slides,poster,web}.yaml
├── templates/catalog.json              # 47-template catalog (ready, adapter-ready, scaffold-only)
├── src/scifig/
│   ├── __init__.py                   # Top-level public API exports
│   ├── main_cli.py / cli.py          # Core CLI (`plan`, `route`, `render`, `audit`, `manifest`, ...)
│   ├── stats_cli.py                  # Autonomous CLI for `scifig stats ...` (lazy backend imports)
│   ├── orchestration_cli.py          # `set`, `derive`, `journal`, `assets` subcommands
│   ├── stats/                        # Lazy biostatistics engine & `stats.json` schema I/O
│   │   ├── agreement.py              # Bland-Altman, Cohen's kappa, Shrout & Fleiss ICC(1,1)..ICC(3,k)
│   │   ├── categorical.py            # Fisher exact, chi-square (+ Cramer's V), McNemar
│   │   ├── compare.py                # 2-group, paired, omnibus, post-hoc, multiplicity corrections
│   │   ├── correlation.py            # Pearson (Fisher-z CI), Spearman
│   │   ├── descriptive.py            # Mean, median, SD, SEM, IQR, CI95, Wilson/Clopper-Pearson CI
│   │   ├── effects.py                # Cohen's d, Hedges' g/j, Glass delta, Cliff delta, OR/RR/RD, bootstrap CI
│   │   ├── pharmacology.py           # 4PL & 3PL Hill dose-response (IC50/EC50, pIC50, R^2)
│   │   ├── regression.py             # OLS, logistic regression; raises MixedModelImportRequiredError on LMM/GLMM
│   │   ├── survival.py               # Kaplan-Meier (Greenwood/log-log CI), log-rank, Cox PH
│   │   └── schema.py                 # `validate_stats_result`, `import_external_stats`, `write_stats_result`
│   ├── plots/                        # Modular zero-pyplot Matplotlib primitives (Fignimble-safe)
│   │   ├── core.py                   # `subdivide_axes`, `make_grouped_bar`, `make_scatter`, `make_trend`, `make_heatmap`
│   │   ├── annotations.py            # `format_pvalue` (Nature/NEJM rules), `add_stat_brackets`
│   │   ├── experimental.py           # Column scatter, summary errorbar, bar+points, box, violin, paired, grouped scatter, SuperPlot, estimation, XY kinetics, dose-response
│   │   ├── clinical.py               # Kaplan-Meier (+ risk table), forest, Bland-Altman, waterfall, swimmer, spider, proportions CI
│   │   └── genomics.py               # Volcano, MA, Manhattan, QQ (lambda_GC), PCA/scree, SBS96 mutational spectrum, enrichment dotplot
│   ├── adapters/                     # Execution/planning adapters for specialized backends
│   ├── fignimble_*.py                # Isolated headless Fignimble runner, journal presets, proportional resizer
│   ├── contract.py / palette.py / journal.py / layout.py / export.py / qc.py / manifest.py / derivatives.py
│   ├── assets.py / biocartoon_cli.py # Per-asset provenance manifests & BioCartoon upstream CLI bridge
│   └── resources/                    # Wheel-packaged mirror of schemas, registry, styles, and catalog
├── examples/showcase/                # 12-panel Fignimble + Bioicons + pyCirclize + genomics + stats reference showcase
├── references/                       # Domain, editorial, style, multipanel, and biostatistics rules
├── docs/                             # Architecture, CLI, Fignimble, QC, licenses, BioCartoon/Manimble guides
└── tests/ & e2e_tests/               # Unit tests and Tier 1-3 E2E scientific verification suites
```

### Packaged Resource Mirror Invariant
If you edit any of these files:
- `assets/render_registry.json` -> mirror to `src/scifig/resources/render_registry.json`
- `schemas/*.json` -> mirror to `src/scifig/resources/<name>.json`
- `styles/**/*.yaml` -> mirror to `src/scifig/resources/...`
- `templates/catalog.json` -> mirror to `src/scifig/resources/template_catalog.json`

Always verify symmetry with `.venv/bin/pytest -q tests/test_resources_sync.py`.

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

Never store canonical project state under `.codex/`, `.claude/`, or another agent-specific directory.

---

## 3. Dependency and Installation Policy

Core `scifig` installs only `jsonschema`, `matplotlib`, `numpy`, and `PyYAML`. Analytical, survival, presentation, and external backends are **optional** and **must never be installed silently behind the user's back**:
- Biostatistics (`[stats]`): `scipy>=1.13`, `statsmodels>=0.14`
- Survival (`[survival]`): `lifelines>=0.29`, `pandas`
- Slides (`[pptx]`): `python-pptx`
- Multi-panel composer (`fignimble`), circular genomics (`pycirclize`), genome browser (`pygenometracks`, GPL-3.0), R (`ComplexHeatmap`, `maftools`, `ComplexUpset`, `forestplot` GPL-2.0), icon discovery (`biocartoon>=0.4.3`), and animation (`manimbler` / `viz-bio-cell-mol`) are resolved cleanly through adapters/CLI bridges and reported rather than auto-installed.

---

## 4. Renderer and Asset Routing Matrix

Inspect `assets/render_registry.json` and `references/domain-renderers.md`, or run `scifig route <figure_type>`. Never force every scientific object into Matplotlib alone.

| Scientific task / `figure_type` | Route ID | Implementation / Adapter | Formats | Notes |
|---|---|---|---|---|
| Experimental biology (box, violin, column-scatter, summary-errorbar, bar-points, paired-change, grouped-scatter, superplot, estimation-plot, xy-kinetics, dose-response) | `matplotlib` | `scifig.plots.experimental` / `matplotlib_template` | `pdf`, `svg`, `png` | Consumes optional `stats.json`; Fignimble-safe `Axes`/`FigureBase`. |
| Clinical / trial endpoints (kaplan-meier, forest-simple, bland-altman, waterfall, swimmer, spider-trajectory, proportions-ci, roc, pr, calibration) | `matplotlib` | `scifig.plots.clinical` / `matplotlib_template` | `pdf`, `svg`, `png` | Mandatory explicit p-values in survival and oncology. |
| Tabular differential omics, GWAS, PCA, SBS96, pathways (volcano, ma-plot, manhattan, qq-plot, pca-variance, mutational-spectrum, enrichment-dotplot) | `matplotlib` | `scifig.plots.genomics` / `matplotlib_template` | `pdf`, `svg`, `png` | Explicit `NA` vs `0` hygiene; dense GWAS scatter rasterized above `5000` points. |
| Manuscript multi-panel & mixed-media composites | `fignimble` | `scifig.adapters.fignimble` / `examples/showcase/` | `pdf`, `svg`, `png`, `tiff` | Preferred manuscript composer. Combines Python `Axes` panels, external PDF/SVG outputs, and BioCartoon/Bioicons SVGs at exact mm coordinates. |
| Circular genomes, chords, SV links, phylogenies | `pycirclize` | `scifig.adapters.pycirclize` | `pdf`, `svg`, `png` | Render at target physical size (for example into `assets/circos.pdf`) and compose via Fignimble `fig.image`. |
| Genome browser / BigWig / BED / Hi-C / locus tracks | `pygenometracks` | `scifig.adapters.pygenometracks` | `pdf`, `svg`, `png` | Generates versioned `tracks.ini` + command manifest. External GPL-3.0 CLI (pins older Matplotlib; keep isolated). |
| Annotated multi-omic heatmaps & oncoprints | `complexheatmap` | `scifig.adapters.complexheatmap` | `pdf`, `svg`, `png` | External R/Bioconductor. Stops rather than silently dropping unmatched sample/feature IDs. |
| MAF somatic cancer genomics & mutational signatures | `maftools` | `scifig.adapters.maftools` | `pdf`, `png` | External R analysis + plotting; record analytical functions and parameters. |
| Complex set intersections | `complexupset` | `scifig.adapters.complexupset` | `pdf`, `svg`, `png` | External R/ggplot. Prefer over multi-set Venn diagrams. |
| Multi-CI table-integrated meta-analysis forest plots | `forestplot-r` | `scifig.adapters.forestplot_r` | `pdf`, `svg`, `png` | External GPL-2.0 R package. Use `make_forest_plot` for standard HR/OR/RR/MD panels. |
| Editable mechanism, cohort, or architecture topology | `drawio-vector` | `scifig.adapters.drawio_vector` | `drawio`, `svg`, `pdf`, `png` | Writes uncompressed `.drawio` XML from `nodes` + `edges` + SVG preview. |
| Biological icons & schematic pictograms | BioCartoon / Bioicons | `biocartoon` CLI + `scifig assets` | `svg`, `png` | **Asset provider, not a renderer.** Search BioCartoon first, visually inspect previews, verify per-icon license/credit, register SHA-256 provenance. |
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
   - **`survival` and `oncology` (`domain_context` = `survival` or `oncology`)**: **explicit p-values are mandatory**; star-only notation (`*`, `**`, `***`) is rejected by `format_pvalue`, `add_stat_brackets`, `validate_contract`, and `audit_statistics_contract`.
   - `experimental` (`domain_context="experimental"`): star notation (`ns`, `*`, `**`, `***`, `****`) is strictly opt-in via `style="stars"` or `style="both"`.
7. **Genomics & clinical numerical hygiene**:
   - Exclude explicit `NA`/`NaN` tokens cleanly and report `na_excluded_n` / `evaluable_n`; never coerce `NA` to `0` or `1`, and distinguish missing SBS96 trinucleotide channels from true `0` counts.
   - Cap exact `p == 0` / `padj == 0` at a finite documented floor (`p_zero_cap`) with a `^` marker rather than `inf`.
   - Rasterize dense GWAS scatter clouds (`> rasterize_threshold`, default `5000`) at the `PathCollection` level while keeping axes, threshold lines, and gene/SNP labels editable vector artists.

---

## 6. Plotting Primitives (`scifig.plots`) and Fignimble Composition Rules

Every plotting function in `scifig.plots` avoids importing `matplotlib.pyplot` and operates exclusively on caller-provided `Axes`, `SubplotSpec`, or `FigureBase` targets so the exact same code works standalone (`finalize_figure`) and inside Fignimble panels (`def draw(fig):`).

### Multi-part Axes Primitives
- **`Axes`-only**: `make_grouped_bar`, `make_scatter`, `make_trend`, `make_heatmap`, `make_column_scatter`, `make_summary_errorbar`, `make_bar_with_points`, `make_box_plot`, `make_violin_plot`, `make_paired_plot`, `make_grouped_scatter`, `make_superplot`, `make_xy_kinetics`, `make_dose_response`, `make_forest_plot`, `make_bland_altman`, `make_waterfall_plot`, `make_swimmer_plot`, `make_spider_plot`, `make_proportions_plot`, `make_volcano_plot`, `make_ma_plot`, `make_manhattan_plot`, `make_qq_plot`, `make_scree_plot`, `make_mutational_spectrum`, `make_enrichment_dotplot`.
- **`AxesTarget` (`Axes`, `SubplotSpec`, or `FigureBase` via `subdivide_axes`)**: `make_kaplan_meier` (returns `{"axes", "ax_km", "ax_risk", ...}` when `show_risk_table=True`), `make_estimation_plot` (returns raw + delta-CI axes), `make_pca_plot` (splits into `(ax_pca, ax_scree)` when `show_scree=True`).

### Non-Obvious API & Visual Details (Avoid Common Mistakes)
- **`make_superplot(..., bracket_kwargs=...)`**: bracket styling keys are `tip_fraction` (NOT `tip_length`), `step_fraction`, `fontsize`, `line_width`, `star_style`, `color`.
- **`make_kaplan_meier(..., risk_table_times=..., hspace=...)`**: when composing in compact Fignimble panels (`<= 55 mm` height), set `hspace >= 0.42` and inspect the risk table (`"0"` vs `"Number at risk"`) so rows never collide.
- **`make_mutational_spectrum`**: draws 6 COSMIC class header bands at `y = 1.01..1.10` in blended coordinates (`clip_on=False`). Disable `constrained_layout` or give `top <= 0.84` headroom inside Fignimble panels so header bands are never clipped.
- **`make_qq_plot`**: `show_lambda_gc=True` formats `$\lambda_{\mathrm{GC}}$` using TeX mathtext; if auditing strict sans-serif font embedding (`Liberation Sans` / `Arial`), either render with `show_lambda_gc=False` and place Unicode `\u03bbGC = ...` text directly, or verify all embedded fonts in the audited PDF.

### Native Fignimble Multi-Panel Rules (`docs/FIGNIMBLE_INTEGRATION.md`)
1. Every panel function signature takes a single Fignimble-managed `Figure` (`def draw(fig):` or custom function name). **Never call `plt.figure()`** inside a panel module.
2. Specify coordinates in physical **millimeters** (`x`, `y`, `w`, `h`) from top-left (`Style(font=..., size=..., linewidth=..., labels=Labels(...))`), and preserve semantic group colors via `Style(palette=...)` or a frozen paper palette.
3. Preserve original sources: use `scifig set adapt` / `scifig journal resize` for non-destructive derivative variants rather than overwriting the canonical figure or blindly stretching panels.
4. Set `align_axes=False` in `Style` when combining heterogeneous panels whose plot margins intentionally differ (e.g., Sankey, enrichment dot plots with wide left pathway names + colorbars, or split KM + risk tables), or declare explicit alignment exemptions in `geometry.json`.

---

## 7. Visual Style, Font Embedding, Biological Assets, and Editorial Critique

### Style Resolution Precedence (Lowest to Highest)
`house` (`styles/house-figures4papers.yaml`) < `domain_profile` (`styles/domain/biomedical.yaml` via `style.domain_profile: "biomedical"`) < `medium_profile` (`manuscript`, `slides`, `poster`, `web`) / journal preset < verified `journal_profile` < frozen `paper_palette` < explicit figure `exceptions` / `style_overrides`.

- `domain_profile: "biomedical"` applies open top/right spines, outward ticks, clean scatter alphas, and readable stroke weights **without** overriding journal dimensions, typography, or semantic palettes.
- Keep PDF/SVG fonts editable and embedded (`pdf.fonttype: 42`, `ps.fonttype: 42`, `svg.fonttype: "none"`). Wrap **both** figure creation and `finalize_figure(...)` inside `with mpl.rc_context(...):`.
- Avoid raw `$...$` TeX mathtext strings in data/axis labels when strict TrueType sans-serif font embedding (`Liberation Sans` / `Arial`) is enforced (`±`, `≥`, `−`, `λ`, `γ` glyphs exist natively in Liberation Sans).

### Editorial & Manuscript Figure Standards
Read `references/house-style.md`, `references/visual-foundations.md`, `references/multipanel.md`, `references/editorial-illustration.md`, `references/visual-critique-rubric.md`, and `docs/EDITORIAL_REFERENCE_ATLAS.md`.

- **No subplot title banners on multi-panel composites**: identify panels using clean lowercase bold panel letters (`a`, `b`, `c`, ...) placed at consistent physical offsets (`add_panel_label` or Fignimble `Labels`), letting axis labels, units, direct callouts, and legends carry meaning.
- **No circular diagrams unless the biology is actually circular/recurrent**: use Sankey/alluvial flows or left-to-right cards for cohort stratification and sequential pipelines; reserve circular coordinates (`pyCirclize`) for genomes, cyclic chromosomes, or bidirectional feedback cycles.
- **Asset-first biological illustration policy** (`docs/EXTERNAL_RESOURCES_MANIMBLE_BIOCARTOON.md`, `docs/LICENSES_AND_ASSETS.md`):
  - Search BioCartoon first (`biocartoon search "term" --icons --no-sql --json`) or browse Bioicons (`duerrsimon/bioicons`) before drawing or AI-generating standard biological objects.
  - Visually inspect rendered previews in a contact sheet and verify SVG `<text>` hygiene (avoid unembedded Base14 fonts inside imported SVGs) before placing icons.
  - Record per-icon author, license, credit, source URL, modifications, usage, and SHA-256 via `scifig assets biocartoon-acquire`, `scifig assets biocartoon-register`, or `scifig.assets.register_bioicon`, and audit with `scifig assets audit`. Never assume all icons share the Bioicons website's MIT license.
- **Mandatory visual review loop**: Never treat passing automated scripts as final proof. Always visually inspect the rendered high-DPI PNG (`view_file` or image viewer) AND run `scifig audit --strict` before marking a figure complete.

---

## 8. Canonical CLI Workflows and Quality Gates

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

scifig audit .scifig/figures/fig1 --min-dpi 300 --strict
scifig preview .scifig/figures/fig1 --ansi --no-open
```

### Multi-Panel Manuscript Figure (Fignimble + External Renderers + Strict QC)
```bash
# Freeze shared manuscript colors & verify contracts
scifig palette freeze .scifig/paper-palette.yaml
scifig palette bind .scifig/paper-palette.yaml .scifig/figures/fig1/contract.yaml

# Render headless Fignimble composite & inspect preflight + geometry
scifig render .scifig/figures/fig1/render.yaml --out-dir results/fig1-qc --execute

# Run strict QC (raster DPI, embedded TrueType PDF fonts, collisions, SVG XML, stats integrity, accessibility)
scifig audit results/fig1.pdf results/fig1.png \
  --contract .scifig/figures/fig1/contract.yaml \
  --stats .scifig/figures/fig1/stats.json \
  --palette .scifig/paper-palette.yaml \
  --min-dpi 300 \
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
- `review`: draft + `scifig audit` checks (fonts, collisions, contrast, physical alignment `<= 1.5 pt` default, `contract_statistics`) + visual inspection of every panel.
- `final`: review + verified journal profile (with recorded source URL and access date via `scifig journal verify`), frozen paper palette snapshot, audited asset licenses, non-drifted `scifig repro-check`, and final-size inspection.

---

## 9. Clean-Room Boundaries and Verification Commands

- **Clean-room & GPL discipline**: `prism-plot`, `ggprism` (GPL-3.0), `ggpubr` (GPL-2.0), `tidyplots`, `statannotations`, `pyGenomeTracks` (GPL-3.0), `forestplot` (GPL-2.0), `figures4papers` (CC BY-NC 4.0), and BioCartoon app (AGPL-3.0) are design references or external adapter boundaries only. Never copy or vendor upstream code; maintain attribution in `docs/REFERENCE_SOURCES.md` and `docs/LICENSES_AND_ASSETS.md`.
- **Mandatory verification before completing repository changes**:

```bash
.venv/bin/python -m compileall -q src tests examples
.venv/bin/ruff check --select F,E9 src tests e2e_tests examples
.venv/bin/pytest -q tests/test_resources_sync.py
.venv/bin/pytest -q tests/
.venv/bin/pytest -q e2e_tests/
```
