# Core CLI

The `scifig` command operates on provider-neutral files under `.scifig/`. It never silently installs optional Python, R, or CLI renderers and never infers scientific meaning from filenames.

## 1. Create and validate a Figure Contract

```bash
scifig plan fig2 \
  --purpose manuscript \
  --claim "ctDNA burden decreases during response and rises at progression" \
  --results-question "How does ctDNA evolve across treatment states?" \
  --figure-type timeline

scifig validate .scifig/figures/fig2/contract.yaml
```

For manuscript figures, add `claim.results_question` before review/final rendering. Record real data sources, exclusions, transformations, statistical choices, and target dimensions in the contract rather than relying on plotting code comments.

## 2. Route a renderer (`--backend auto|r|python`)

```bash
scifig route roc
scifig route raincloud
scifig route consort-flow
scifig route volcano --backend r
scifig route volcano --backend python
scifig route --contract .scifig/figures/fig2/contract.yaml --backend auto --write-back
```

Routing is deterministic metadata resolution across all **23 registered renderers** (`matplotlib`, `ggplot2-r`, `consort-r`, `ggalluvial-r`, `ggsurvfit-r`, `forestploter-r`, `ggraph-r`, `shapviz-r`, `ggtree-r`, `plotgardener-r`, `gt-table-r`, `svg-compose`, `fignimble`, `pycirclize`, `pygenometracks`, `complexheatmap`, `maftools`, `complexupset`, `forestplot-r`, `drawio-vector`, `nf-metro`, `manimble`, `blender-biomedical`). It never silently installs or executes external dependencies.

- `--backend auto` (default): preserves all historical defaults while routing new domain-specific figure types directly to their best R or `svg-compose` renderer.
- `--backend r` (or `preferred_backend: r` in `.scifig/project.yaml`): prefers R renderers on overlapping quantitative/clinical/genomic types (selecting specialized R adapters such as `ggsurvfit-r`, `forestploter-r`, or `complexheatmap` ahead of generic `ggplot2-r` when both match).
- `--backend python`: prefers Python/Matplotlib/Fignimble/pyCirclize renderers for zero-R pipelines.

## 3. Snapshot, evolve, and bind a paper palette

```bash
scifig palette validate .scifig/paper-palette.yaml
scifig palette freeze .scifig/paper-palette.yaml
scifig palette bind .scifig/paper-palette.yaml .scifig/figures/fig1/contract.yaml .scifig/figures/fig2/contract.yaml
scifig palette cross-check .scifig/paper-palette.yaml .scifig/figures/*/contract.yaml
```

Here `freeze` means **record a reproducible snapshot**, not make the palette immutable forever. It normalizes hexadecimal colors, switches status to `frozen`, and writes a SHA-256 lock. Use `scifig palette thaw` to return it to editable draft status, change colors deliberately, then freeze again to produce a new snapshot hash. Cross-figure drift is advisory by default; add `--strict` only for a final reproduction gate.

## 4. Audit and preview rendered outputs (`--editorial`, `--check-parity`)

```bash
# Audit explicit files or point directly at a figure directory
scifig audit .scifig/figures/fig2 --min-dpi 300 --editorial --check-parity --strict

scifig audit results/fig2.svg results/fig2.pdf results/fig2.png \
  --min-dpi 300 \
  --journal-profile .scifig/journals/target.json \
  --geometry .scifig/figures/fig2/geometry.json \
  --palette .scifig/paper-palette.yaml \
  --contract .scifig/figures/fig2/contract.yaml \
  --stats .scifig/figures/fig2/stats.json \
  --qa-dir results/qc \
  --report .scifig/figures/fig2/audit.json \
  --editorial \
  --check-parity \
  --strict

# Build raster PNG preview, offline HTML5 QC inspector, and optional ANSI terminal art
scifig preview .scifig/figures/fig2 --ansi --no-open
```

The modular `scifig.qc` auditor inspects:
- **Rasters**: physical PNG `pHYs` DPI (`--min-dpi`), dimensions, blank/transparency screening.
- **PDFs**: extractable text, embedded fonts, replacement glyphs, physical `width_mm`/`height_mm`, span `min_font_pt`/`max_font_pt`, word collisions, and always-on text hygiene.
- **SVGs**: valid XML, `viewBox`, dimensions, `duplicate_svg_ids` (error), `svg_unsupported_css` (`light-dark()`, `var(--)`, `color-mix()`, `@media (prefers-color-scheme)`), `nested_svg_opaque_bg_rect`, `panel_letter_occluded`, `unscoped_svglite_css`, always-on text hygiene (`llm_typography_tic`, `placeholder_text`, `tool_watermark`), and physical/font metadata.
- **`--editorial`** *(opt-in)*: enforces anti-LLM-tic layout rules (`panel_letter_with_title`, `decorative_divider_line`, `uniform_rounded_cards`).
- **`--check-parity`** *(opt-in)*: compares sibling SVG, PDF, and PNG outputs for physical mm dimension parity (`<= 0.5 mm`), SVG->PDF text token recall (`>= 0.90`, flagging outlined text), and PDF-vs-PNG pixel MAE parity.
- **Contracts & journal profiles**: `--journal-profile`, physical alignment (`<= 1.5 pt`), palette contrast/Delta-E, `contract_accessibility`, and `contract_statistics` (verifying `stats_sha256` drift, explicit error-bar types, multiple-testing corrections, and mandatory explicit p-values in survival/oncology).

By default only audit errors return exit code `2`; `--strict` turns any warning or error into a blocking exit code `2` gate. See `docs/QC.md` for all finding codes.

### Export an SVG master to embedded-font PDF and exact-DPI PNG

```bash
scifig export-svg results/fig2.svg \
  --pdf results/fig2.pdf \
  --png results/fig2.png \
  --dpi 600
```

`export-svg` embeds local TrueType Arial/Liberation Sans fonts directly into the vector PDF and writes an exact `pHYs` DPI chunk into the rendered PNG. On macOS Apple Silicon when `cairosvg` is used, export `DYLD_FALLBACK_LIBRARY_PATH=/opt/homebrew/lib`.

## 5. Create and verify a reproducibility manifest

```bash
scifig manifest .scifig/figures/fig2/contract.yaml \
  --renderer matplotlib \
  --palette .scifig/paper-palette.yaml \
  --stats .scifig/figures/fig2/stats.json \
  --input data/fig2.tsv \
  --code scripts/fig2.py \
  --output results/fig2.pdf \
  --output results/fig2.png \
  --command "python scripts/fig2.py" \
  --write .scifig/figures/fig2/manifest.json

scifig repro-check .scifig/figures/fig2/manifest.json
```

The manifest records contract/palette/stats hashes, input/code/output hashes, renderer identity/version, command, Python/platform/package versions (plus optional R runtime provenance via `scifig r env-snapshot` / `capture_environment(include_r=True)`). `repro-check` fails when any recorded file or bound artifact has drifted.

## 6. Package a frozen figure

```bash
scifig package \
  .scifig/figures/fig2/contract.yaml \
  .scifig/figures/fig2/manifest.json \
  --out packages/fig2
```

Packaging refuses a drifted manifest and creates a portable bundle containing the contract, manifest, rendered outputs, palette when available, and checksums.

## 7. Discover, initialize, render, and inspect a reusable template

```bash
scifig template list --status ready --human
scifig template show column-scatter --human
scifig help template init

# Zero-YAML CLI pipeline with column mapping, bound stats.json, PDF/SVG/PNG output, and preview
scifig template init column-scatter fig3a \
  --out-dir .scifig/figures/fig3a \
  --data data/fig3a.csv \
  --stats .scifig/figures/fig3a/stats.json \
  --col group=arm --col value=foci_count \
  --opt layout=beeswarm \
  --ylabel "Foci / cell" \
  --claim "Knockout increases foci relative to WT" \
  --results-question "How do knockouts alter foci counts?" \
  --execute --preview --no-open

# Or plan and apply runtime overrides separately:
scifig render .scifig/figures/fig3a/render.yaml
scifig render .scifig/figures/fig3a/render.yaml --contract .scifig/figures/fig3a/contract.yaml --formats pdf png --execute --preview --no-open
```

External adapters never install their own dependencies. Plan files and generated R/Python/config scripts remain inspectable.

## 8. Build, audit, and optionally export ELN provenance for a figure set

```bash
scifig set init paper-main \
  .scifig/figures/fig1/contract.yaml \
  .scifig/figures/fig2/contract.yaml \
  --purpose manuscript \
  --output fig1=results/fig1.pdf \
  --output fig2=results/fig2.pdf \
  --out .scifig/figure-set.json

scifig set audit .scifig/figure-set.json --root .

# Optional: tool-agnostic SHA-256 provenance export for external ELNs or ledgers
scifig set eln-export .scifig/figure-set.json \
  --root . \
  --out .scifig/eln-figure-provenance.json
```

## 9. Derive slides, poster, web, or PowerPoint assets

```bash
scifig derive \
  .scifig/figures/fig2/contract.yaml \
  .scifig/figures/fig2/render.yaml \
  --purpose slides \
  --out-dir derivatives/fig2-slides

scifig derive \
  .scifig/figures/fig2/contract.yaml \
  .scifig/figures/fig2/render.yaml \
  --purpose slides \
  --powerpoint \
  --out-dir derivatives/fig2-ppt
```

These are true re-renders from the same scientific specification, not enlarged manuscript rasters.

## 10. Generate conservative caption and alt-text scaffolds

```bash
scifig text .scifig/figures/fig2/contract.yaml \
  --out .scifig/figures/fig2/text-artifacts.json
```

## 11. Optional PPTX-native composition

```bash
python -m pip install -e '.[pptx]'
scifig pptx derivatives/fig1-ppt/figure.png derivatives/fig2-ppt/figure.png \
  --title "Figure 1" --title "Figure 2" \
  --out figures.pptx
```

## 12. Optional Manimble handoff and BioCartoon asset registration

```bash
scifig route animated-scientific-presentation
scifig render presentations/manimble.yaml --out-dir .scifig/render-plans/manimble
scifig render presentations/manimble-package.yaml --execute

biocartoon search mitochondria --icons --no-sql --json
biocartoon get BA001505 --json > asset.json
scifig assets biocartoon-acquire BA001505 --used-in fig2
scifig assets biocartoon-register --metadata asset.json --file assets/selected.svg --used-in fig2
scifig assets biocartoon-search mitochondria
scifig assets audit --manifest .scifig/assets/biocartoon.json
```

See `docs/EXTERNAL_RESOURCES_MANIMBLE_BIOCARTOON.md` for details.

## 13. Verify a journal profile explicitly

```bash
scifig journal init "Target Journal" --out .scifig/journals/target.json
scifig journal validate .scifig/journals/target.json

scifig journal verify .scifig/journals/target.json \
  --source "OFFICIAL_SOURCE_URL_OR_REFERENCE" \
  --accessed-at 2026-09-24 \
  --requirements-json verified-requirements.json
```

## 14. Run renderer-independent biomedical statistics (`scifig stats`)

Optional extras (`pip install -e '.[stats]'` for `scipy`/`statsmodels`; `pip install -e '.[survival]'` for `lifelines`) power `scifig stats` while keeping `list-methods` and `validate` dependency-free:

```bash
scifig stats list-methods

scifig stats describe data.tsv --group arm --value score --out stats.json
scifig stats compare data.tsv --method welch_t --group arm --value score --out stats.json
scifig stats compare data.tsv --method anova --posthoc tukey --group arm --value score --out stats.json
scifig stats categorical data.tsv --method fisher --row arm --col response --out stats.json
scifig stats correlate data.tsv --method spearman --x x --y y --out stats.json
scifig stats regress data.tsv --model logistic --y outcome --x arm age --out stats.json
scifig stats dose-response assay.tsv --dose conc --response viability --model 4pl --out stats.json
scifig stats survival km.tsv --method km_logrank --duration months --event event --group arm --out stats.json
scifig stats survival cox.tsv --method cox_ph --duration months --event event --covariates arm,age --out stats.json
scifig stats agreement raters.tsv --method icc --icc-model "ICC(2,1)" --cols r1,r2,r3,r4 --out stats.json

# Validate internal or external (R lme4/glmmTMB/DESeq2/edgeR/limma) stats.json
scifig stats validate stats.json
scifig stats validate r_lmm.json --import-external --source-file cohort.tsv --out stats.json
```

## 15. Inspect and manage the R visualization ecosystem (`scifig r`)

The `scifig r` subcommand group probes external `Rscript` environments, browses the 101-package / 9-domain CRAN & Bioconductor catalog (`assets/r_packages_registry.json`), materializes the packaged `scifig_theme.R`, captures SHA-256 environment snapshots, and emits **read-only** installation scripts (never auto-executed):

```bash
# Check Rscript, renv, Cairo/SVG capabilities, Arial/Liberation Sans font parity, and packages
scifig r doctor --human
scifig r doctor --tiers core clinical_oncology --strict

# Browse the 101-package catalog by tier, domain, figure type, repo, or license
scifig r catalog --domain oncology --human
scifig r catalog --tier ml_dl_interpretability --license-contains MIT --human
scifig r catalog --figure-type raincloud

# Emit a read-only CRAN/Bioconductor (or renv::install) script — never executed automatically
scifig r install-plan --tiers core clinical_oncology
scifig r install-plan --domains genomics oncology --renv --out scripts/install_r_viz.R

# Copy packaged scifig_theme.R into a standalone R project
scifig r init-theme --out r/scifig_theme.R

# Capture a SHA-256-hashed R environment snapshot for manifest provenance
scifig r env-snapshot --packages ggplot2 svglite consort ggsurvfit --out .scifig/r-environment.json
```

## 16. Build pure-vector multi-backend SVG plates (`scifig compose`)

The `scifig compose` subcommand group assembles transparent SVG panels from R `svglite`, Matplotlib, `plotnine`, raw SVGs, or optional external adapters into a Swiss-grid publication plate with DOM CSS/ID sanitization, anchor-snapped 2D orthographic icons, standalone module exports, and integrated `scifig.qc` checks:

```bash
# Inspect auto-detected backend, viewBox, and embedded anchors in a panel SVG
scifig compose inspect-anchors panels/cohort.svg --backend r-svglite --anchors panels/cohort_anchors.json
scifig compose inspect-anchors panels/panel_b.svg --backend auto

# Build a composite plate + standalone constitutive modules from compose.yaml
scifig compose build compose.yaml \
  --out-dir results/fig1 \
  --format svg --format pdf --format png \
  --dpi 300 \
  --qc --editorial-qc --check-parity --strict-qc
```

Use `--no-modules` to skip standalone panel module exports, `--stem <name>` to override `figure_id`, and `--strict-qc` to exit with code `2` whenever any QC, editorial, or parity finding is reported. See `schemas/compose-spec.schema.json`, `references/multipanel.md`, and `docs/QC.md` for details.
