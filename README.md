# scientific-figures

`scientific-figures` is a renderer-agnostic, LLM-agnostic toolkit for reproducible scientific figures used in manuscripts, presentations, posters, reports, and web communication.

It separates four concerns that are often mixed together:

1. **scientific intent** — what the figure must establish;
2. **visual system** — typography, color, axes, layout, panel hierarchy, and export conventions;
3. **renderer selection** — Matplotlib, R/Bioconductor, pyGenomeTracks, pyCirclize, Draw.io, Blender, or another specialized backend;
4. **quality control** — rendered geometry, typography, collisions, accessibility, provenance, and reproducibility.

## Design principles

- Scientific correctness is more important than visual polish.
- The default quantitative house style is a clean reimplementation of conventions observed in `ChenLiu-1996/figures4papers`; no upstream code or prose is vendored.
- Multi-panel figures are organized as scientific arguments, not dashboards.
- A paper can snapshot a semantic palette so recurring methods, cohorts, treatments, states, and outcomes stay coherent across figures while remaining explicitly evolvable.
- Manuscript, slide, poster, and web outputs are re-rendered from the same scientific specification rather than raster-resized from one another.
- Specialized scientific software remains specialized; this repository orchestrates it instead of reimplementing it.
- Every external asset and every nontrivial transformation must be traceable.
- Canonical agent/project state is provider-neutral so ChatGPT, Codex, Claude, Cursor, or another capable agent can use the same contracts.


## Editorial-quality conceptual figures

For journal-review schematics, mechanism diagrams, graphical abstracts, workflows, feedback cycles and other editorial figures, the repository adds an **art-direction layer** on top of the existing renderers:

- [Editorial illustration and composition principles](references/editorial-illustration.md) — meaning-first layout, nondecorative biology, and BioCartoon asset-first composition;
- [Nature/Cell Press visual-reference atlas](docs/EDITORIAL_REFERENCE_ATLAS.md) — vetted links with context, example figure analyses and source/license limitations;
- [Visual critique and repair rubric](references/visual-critique-rubric.md) — inspect actual final-size renders, identify defects and rerender;
- [Reusable agent prompt with three example briefs](prompts/editorial-figure-director.md) — conditional cycle, biological pathway and oncology/AI multipanel.

These references help agents make editorial decisions; they **do not** claim endorsement by a publisher, mandate a fixed palette, or replace venue-specific requirements. Source illustrations are linked rather than copied. See [the agent skill](skills/scientific-figures/SKILL.md).


## Architecture

```text
request / data / manuscript context
              |
              v
        Figure Contract
              |
              v
   renderer + style routing
              |
     +--------+---------+----------------+----------------+
     |                  |                |                |
 Matplotlib       R/Bioconductor   genome tools     vector / 3D
     |                  |                |                |
     +------------------+----------------+----------------+
                              |
                              v
                       multi-panel compose
                              |
                              v
                         rendered QC
                              |
                              v
                 paper / slides / poster / web
```

See [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md), [`references/house-style.md`](references/house-style.md), and [`docs/REFERENCE_SOURCES.md`](docs/REFERENCE_SOURCES.md).

## Current capabilities

The repository now provides the complete V1.0–V1.3 stack:

- Python style/export/layout helpers under `src/scifig/`;
- exact-canvas export by default (tight cropping is opt-in);
- packaged runtime registry, schemas, house style, and medium profiles;
- Figure Contract creation/validation and deterministic renderer routing;
- versioned paper-palette snapshots with SHA-256 lock, contract binding, thaw/revision, and cross-figure drift audit;
- raster/PDF/font/glyph/collision/alignment/accessibility QC, advisory for visual preferences by default;
- reproducibility manifests, environment capture, drift checks, and portable packaging;
- adapters for pyCirclize, pyGenomeTracks, ComplexHeatmap, maftools, ComplexUpset, R forestplot, Bioicons, editable Draw.io, and the external `viz-bio-cell-mol` workflow;
- reusable templates for model performance, distributions, clinical timelines, KM/forest, CNV/lollipop/signatures, heatmaps/oncoprints, genome tracks, Circos, UpSet, MAF figures, cohort flow, ML architecture, and biological mechanisms;
- figure-set manifests and cross-figure consistency review;
- true manuscript/slides/poster/web derivatives from the same scientific specification;
- PowerPoint-oriented SVG + transparent PNG derivatives and an optional PPTX composition layer;
- conservative caption/alt-text scaffolds and explicit journal-profile verification.

See [`docs/TEMPLATES.md`](docs/TEMPLATES.md), [`docs/ORCHESTRATION.md`](docs/ORCHESTRATION.md), and [`docs/ROADMAP.md`](docs/ROADMAP.md).

## Optional Manimble and BioCartoon resources

Two external resources extend the toolkit without replacing its canonical Figure Contracts or existing renderers:

- **[Manimble](https://pachterlab.github.io/Manimble/)**: macOS 13+ graphical editor for Python/Manim Slides decks, scientific animations, and presentations. `scifig render` generates a reproducible deck handoff or plans conversion of an existing `.manimble` package with `manimbler`. Native PowerPoint/Keynote export happens in the app, not in the package-conversion CLI.
- **[BioCartoon](https://biocartoon.com/)**: searchable catalogue and illustration editor for biomedical SVG/PNG assets. Search and inspect icon metadata with the separate `biocartoon` CLI/MCP, then use `scifig assets biocartoon-register` to record selected local assets, their individual credits/licenses and SHA-256 hashes.

These tools are **not automatically installed**. Avoid bulk vendoring artworks; retain their original per-icon licenses. See [the integration guide](docs/EXTERNAL_RESOURCES_MANIMBLE_BIOCARTOON.md) for commands, platform limits, scientific QC, and source references.

**Default illustration workflow:** when a biology figure or slide needs an icon or illustrated object, check BioCartoon first rather than generating a generic replacement from scratch. Prefer visually verified, scientifically accurate existing SVG/PNG assets, and combine them with custom vector layouts, quantitative plots or original/generated elements when necessary. For animated explanations, Manimble can integrate BioCartoon icons with Manim objects. This is a flexible asset-selection preference, not a change to quantitative renderer routing or licensing requirements.

## Install for development

```bash
python -m pip install -e '.[dev,qc]'
pytest
```

For optional native PowerPoint composition:

```bash
python -m pip install -e '.[pptx]'
```

The core intentionally keeps specialized backends external. R/Bioconductor tools, `pyGenomeTracks`, diagrams.net/Draw.io, Blender, and similar tools are not silently installed.

## CLI quick start

```bash
scifig plan fig1 --purpose manuscript --claim "Main scientific claim" --figure-type roc
scifig validate .scifig/figures/fig1/contract.yaml
scifig route --contract .scifig/figures/fig1/contract.yaml --write-back

scifig palette freeze .scifig/paper-palette.yaml  # snapshot, not permanent immutability
scifig palette bind .scifig/paper-palette.yaml .scifig/figures/fig1/contract.yaml

scifig audit results/fig1.pdf results/fig1.png \
  --geometry .scifig/figures/fig1/geometry.json \
  --palette .scifig/paper-palette.yaml \
  --contract .scifig/figures/fig1/contract.yaml

scifig template init roc fig2a \
  --out-dir .scifig/figures/fig2a \
  --data data/fig2a.tsv \
  --claim "The model discriminates the two classes"
scifig render .scifig/figures/fig2a/render.yaml --execute

scifig derive \
  .scifig/figures/fig2a/contract.yaml \
  .scifig/figures/fig2a/render.yaml \
  --purpose slides --powerpoint \
  --out-dir derivatives/fig2a-ppt
```

See [`docs/CLI.md`](docs/CLI.md) for the complete workflow and [`docs/QC.md`](docs/QC.md) for the meaning and limitations of each automated gate.


## Fignimble: preferred multipanel composer

Use [Fignimble](https://pachterlab.github.io/Fignimble/) first for manuscript multipanel and mixed-media composition; preserve Matplotlib, R/Bioconductor, SVG/Draw.io, BioCartoon and genomic renderers as panel producers. Simple plots and specialized stand-alone figures retain their existing routes. The dependency is optional. Read [Fignimble workflow](docs/FIGNIMBLE_INTEGRATION.md) before authoring, adapting or exporting. Use a verified journal profile rather than assuming an upstream preset is a current mandate. Never overwrite existing scientific sources or silently relabel manuscript references.

For an article-wide non-destructive journal adaptation plan: `scifig set adapt .scifig/figure-set.json --journal 'npj Genomic Medicine' --out-dir derivatives/npj-genmed`. Review and render the new specs; existing specialized figures are explicitly listed for review. No original source is overwritten.

For a supported literal native layout, `scifig journal resize fig1.py --width-mm 180 --out fig1_variant.py` creates a new editable source with proportional panel geometry and unchanged point sizes. Width is explicit, not automatically inferred from an unverified journal preset.

For new journals keep the exact upstream-shaped preset entries in `src/scifig/resources/fignimble_journals.json`; add source-specific verified facts separately using the existing journal profile workflow. Do not label estimated numeric defaults as journal obligations.
