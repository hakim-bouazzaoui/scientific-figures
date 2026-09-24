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

Routing is deterministic metadata resolution only. It never silently installs or executes an external dependency. Adapter-backed execution is added separately for pyCirclize, pyGenomeTracks, ComplexHeatmap, maftools, ComplexUpset, forestplot, Bioicons, and `viz-bio-cell-mol`.

## 3. Snapshot, evolve, and bind a paper palette

```bash
scifig palette validate .scifig/paper-palette.yaml
scifig palette freeze .scifig/paper-palette.yaml
scifig palette bind .scifig/paper-palette.yaml .scifig/figures/fig1/contract.yaml .scifig/figures/fig2/contract.yaml
scifig palette cross-check .scifig/paper-palette.yaml .scifig/figures/*/contract.yaml
```

Here `freeze` means **record a reproducible snapshot**, not make the palette immutable forever. It normalizes hexadecimal colors, switches the current version to `status: frozen`, and writes a SHA-256 lock. Use `scifig palette thaw` to return it to editable draft status, change colors or semantic roles deliberately, then freeze again to create a new snapshot/hash. Existing figure contracts keep the hash of the snapshot they used. Cross-figure drift is advisory by default; add `--strict` only for a deliberate final reproduction gate.

## 4. Audit rendered outputs

```bash
scifig audit results/fig2.pdf results/fig2.png \
  --geometry .scifig/figures/fig2/geometry.json \
  --palette .scifig/paper-palette.yaml \
  --contract .scifig/figures/fig2/contract.yaml \
  --qa-dir results/qc \
  --report .scifig/figures/fig2/audit.json
```

The current core audits raster sanity, PDF extractable text/fonts/replacement glyphs, text collisions, declared panel alignment in physical points, palette contrast/perceptual separation, and contract-level accessibility declarations. Font embedding, color separation, collisions, and the 1.5 pt alignment target are **warnings by default**. Use `--strict` only when you intentionally want selected visual deviations to become blocking. The 1.5 pt value is an internal QC target, not a journal rule.

## 5. Create and verify a reproducibility manifest

```bash
scifig manifest .scifig/figures/fig2/contract.yaml \
  --renderer matplotlib \
  --palette .scifig/paper-palette.yaml \
  --input data/fig2.tsv \
  --code scripts/fig2.py \
  --output results/fig2.pdf \
  --output results/fig2.png \
  --command "python scripts/fig2.py" \
  --write .scifig/figures/fig2/manifest.json

scifig repro-check .scifig/figures/fig2/manifest.json
```

The manifest records contract/palette hashes, input/code/output hashes, renderer identity/version, command, Python/platform information, and key package versions. `repro-check` fails when a recorded file or bound contract/palette has drifted.

## 6. Package a frozen figure

```bash
scifig package \
  .scifig/figures/fig2/contract.yaml \
  .scifig/figures/fig2/manifest.json \
  --out packages/fig2
```

Packaging refuses a drifted manifest and creates a portable bundle containing the contract, manifest, rendered outputs, palette when available, and checksums.
