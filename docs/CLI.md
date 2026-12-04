# Core CLI

The `scifig` command operates on provider-neutral files under `.scifig/`. It does not install optional renderers or infer scientific meaning from filenames.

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

## 2. Route a renderer

```bash
scifig route roc
scifig route oncoprint
scifig route --contract .scifig/figures/fig2/contract.yaml --write-back
```

Routing is deterministic metadata resolution only. It never silently installs or executes an external dependency. Adapter-backed execution is available for Matplotlib templates, pyCirclize, pyGenomeTracks, ComplexHeatmap, maftools, ComplexUpset, forestplot, Draw.io-compatible vector sources, and the `viz-bio-cell-mol` handoff.

## 3. Snapshot, evolve, and bind a paper palette

```bash
scifig palette validate .scifig/paper-palette.yaml
scifig palette freeze .scifig/paper-palette.yaml
scifig palette bind .scifig/paper-palette.yaml .scifig/figures/fig1/contract.yaml .scifig/figures/fig2/contract.yaml
scifig palette cross-check .scifig/paper-palette.yaml .scifig/figures/*/contract.yaml
```

Here `freeze` means **record a reproducible snapshot**, not make the palette immutable forever. It normalizes hexadecimal colors, switches the current version to `status: frozen`, and writes a SHA-256 lock. Use `scifig palette thaw` to return it to editable draft status, change colors or semantic roles deliberately, then freeze again to create a new snapshot/hash. Existing figure contracts keep the hash of the snapshot they used. Cross-figure drift is advisory by default; add `--strict` only for a deliberate final reproduction gate.

## 4. Audit and preview rendered outputs

```bash
# Audit explicit files or point directly at a figure directory
scifig audit .scifig/figures/fig2 --min-dpi 300 --strict

scifig audit results/fig2.pdf results/fig2.png results/fig2.svg \
  --min-dpi 300 \
  --journal-profile .scifig/journals/target.json \
  --geometry .scifig/figures/fig2/geometry.json \
  --palette .scifig/paper-palette.yaml \
  --contract .scifig/figures/fig2/contract.yaml \
  --stats .scifig/figures/fig2/stats.json \
  --qa-dir results/qc \
  --report .scifig/figures/fig2/audit.json \
  --strict

# Build raster PNG preview, offline HTML5 QC inspector, and optional ANSI terminal art
scifig preview .scifig/figures/fig2 --ansi --no-open
```

The auditor inspects rasters (including physical PNG `pHYs` DPI against `--min-dpi`), PDFs (extractable text, fonts, replacement glyphs, physical `width_mm`/`height_mm`, span `min_font_pt`/`max_font_pt`, and text collisions), `.svg` masters (valid XML, `viewBox`, text extraction, replacement glyphs, external `<image>` hrefs, and typography tics), optional `--journal-profile` compliance, declared panel alignment in physical points, palette contrast/perceptual separation, contract-level accessibility (`contract_accessibility`), and statistical integrity (`contract_statistics`, verifying `stats_sha256` drift, explicit error-bar types, multiple-testing corrections, and mandatory explicit p-values in survival/oncology). Passing a directory automatically discovers `output.*` / `figure.*`, `contract.yaml`, and `stats.json`. `scifig preview` writes a self-contained HTML5 viewer (`preview.html` with zoom, physical column-width simulation, collision overlays, and font/QC metadata) plus a high-DPI PNG and optional 24-bit ANSI terminal thumbnail (`--ansi`). By default only audit errors return exit code `2`; passing `--strict` turns any warning or error into a blocking exit code `2` gate. The 1.5 pt alignment tolerance is an internal QC target, not a journal rule.

### Export an SVG master to embedded-font PDF and exact-DPI PNG

```bash
scifig export-svg results/fig2.svg \
  --pdf results/fig2.pdf \
  --png results/fig2.png \
  --dpi 600
```

`export-svg` embeds local TrueType Arial fonts directly into the vector PDF (avoiding MuPDF's unembedded Helvetica substitution) and writes an exact `pHYs` DPI chunk into the rendered PNG so automated journal preflights read the target resolution accurately. On macOS Apple Silicon when `cairosvg` is used in your pipeline, export `DYLD_FALLBACK_LIBRARY_PATH=/opt/homebrew/lib` so Homebrew Cairo/Pango libraries resolve cleanly.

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

The manifest records contract/palette/stats hashes, input/code/output hashes, renderer identity/version, command, Python/platform information, and key package versions (including optional `scipy`, `statsmodels`, and `lifelines` when installed). `repro-check` fails when a recorded file or bound contract/palette/stats artifact has drifted.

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

External adapters never install their own dependencies. Plan files and generated scripts/configuration remain inspectable. For tabular Matplotlib templates, `.csv` comma delimiters are auto-detected, any custom column header can be mapped via `--col CANONICAL=COLUMN` or shorthand flags (`--group`, `--value`, `--replicate`, `--dose`, `--response`, `--duration`, `--event`, etc.), any option shown by `scifig template show <id> --human` can be set via repeatable `--opt KEY=VALUE` (for example, `--opt show_risk_table=true` or `--opt hspace=0.45`), and `--no-open` suppresses desktop browser opening during headless runs.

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

Typography and palette consistency findings are advisory. Missing contracts remain integrity errors. `scifig set eln-export` is strictly optional (never required by `plan`, `validate`, `audit`, `manifest`, `repro-check`, `package`, or `set audit`) and writes a deterministic, privacy-safe SHA-256 JSON provenance export linking each figure's contract, palette snapshot, inputs, code, rendered outputs, and audit summary for external Electronic Lab Notebooks or reproducibility ledgers.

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

For Matplotlib templates, the derivative canvas, typography, and transparency are applied at render time. These are true re-renders from the same scientific specification, not enlarged manuscript rasters.

## 10. Generate conservative caption and alt-text scaffolds

```bash
scifig text .scifig/figures/fig2/contract.yaml \
  --out .scifig/figures/fig2/text-artifacts.json
```

These drafts intentionally do not invent sample sizes, tests, p-values, confidence intervals, or exclusions.

## 11. Optional PPTX-native composition

Install the optional dependency when needed:

```bash
python -m pip install -e '.[pptx]'
```

Then:

```bash
scifig pptx derivatives/fig1-ppt/figure.png derivatives/fig2-ppt/figure.png \
  --title "Figure 1" --title "Figure 2" \
  --out figures.pptx
```

The PPTX file is a presentation artifact, not the scientific source of truth.

## 12. Optional Manimble handoff and BioCartoon asset registration

```bash
# Manimble: optional external editor or packaged conversion
scifig route animated-scientific-presentation
scifig render presentations/manimble.yaml --out-dir .scifig/render-plans/manimble
# For an existing .manimble package, the corresponding render spec can plan conversion:
scifig render presentations/manimble-package.yaml
# Conversion only by explicit opt-in, once manimbler is separately installed:
scifig render presentations/manimble-package.yaml --execute

# BioCartoon: discover icons using separately installed upstream CLI:
biocartoon search mitochondria --icons --json
biocartoon get BA001505 --json > asset.json
# Download an SVG *only if get confirms SVG support*; otherwise choose PNG.
# After visual inspection and per-asset license review, automatic fetch + provenance:
scifig assets biocartoon-acquire BA001505 --used-in fig2
# Reuse the already-downloaded file in another figure without a new download:
scifig assets biocartoon-acquire BA001505 --used-in fig3
# Or use upstream fetch and the separate register command:
biocartoon fetch BA001505 --out assets/selected.svg
scifig assets biocartoon-register --metadata asset.json --file assets/selected.svg --used-in fig2
scifig assets biocartoon-search mitochondria
scifig assets audit --manifest .scifig/assets/biocartoon.json
```

BioCartoon registration is offline and stores the original per-icon author, credit, license, source and local file SHA-256. Manimble deck handoff does not launch the macOS GUI, and `manimbler` package conversion does not export PPTX. See `docs/EXTERNAL_RESOURCES_MANIMBLE_BIOCARTOON.md` for correct YAML specs, limitations and licenses.

## 13. Verify a journal profile explicitly

```bash
scifig journal init "Target Journal" --out .scifig/journals/target.json
scifig journal validate .scifig/journals/target.json

scifig journal verify .scifig/journals/target.json \
  --source "OFFICIAL_SOURCE_URL_OR_REFERENCE" \
  --accessed-at 2026-09-24 \
  --requirements-json verified-requirements.json
```

A profile cannot be marked `verified` without recorded sources, access date, and explicit requirements. The tool never treats remembered journal conventions as verified policy.

## 14. Run renderer-independent biomedical statistics (`scifig stats`)

Optional extras (`pip install -e '.[stats]'` for `scipy`/`statsmodels`; `pip install -e '.[survival]'` for `lifelines`) power the autonomous `scifig stats` CLI while keeping `list-methods` and `validate` dependency-free:

```bash
# Discover all methods, required/optional flags, and external R LMM/GLMM import workflow
scifig stats list-methods

# Descriptive, 2-group/paired/omnibus/post-hoc, categorical, correlation, regression, dose-response
scifig stats describe data.tsv --group arm --value score --out stats.json
scifig stats compare data.tsv --method welch_t --group arm --value score --out stats.json
scifig stats compare data.tsv --method anova --posthoc tukey --group arm --value score --out stats.json
scifig stats categorical data.tsv --method fisher --row arm --col response --out stats.json
scifig stats correlate data.tsv --method spearman --x x --y y --out stats.json
scifig stats regress data.tsv --model logistic --y outcome --x arm age --out stats.json
scifig stats dose-response assay.tsv --dose conc --response viability --model 4pl --out stats.json

# Survival (lifelines) and clinical agreement (Bland-Altman, Kappa, explicit Shrout & Fleiss ICC)
scifig stats survival km.tsv --method km_logrank --duration months --event event --group arm --out stats.json
scifig stats survival cox.tsv --method cox_ph --duration months --event event --covariates arm,age --out stats.json
scifig stats agreement raters.tsv --method icc --icc-model "ICC(2,1)" --cols r1,r2,r3,r4 --out stats.json

# Validate internal or external (R lme4/glmmTMB/DESeq2) stats.json
scifig stats validate stats.json
scifig stats validate r_lmm.json --import-external --source-file cohort.tsv --out stats.json

# Audit statistical integrity and bind stats.json SHA-256 into reproducibility manifest
scifig audit results/fig.pdf --contract contract.yaml --stats stats.json --strict
scifig manifest contract.yaml --renderer matplotlib --stats stats.json --output results/fig.pdf --write manifest.json
```

See `references/biomedical-stats.md` and `docs/ORCHESTRATION.md` for details.

