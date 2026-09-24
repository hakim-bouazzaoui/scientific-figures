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

## V1 core

The core now provides:

- Python style/export/layout helpers under `src/scifig/`;
- exact-canvas export by default (tight cropping is opt-in);
- packaged runtime registry, schemas, house style, and medium profiles;
- Figure Contract creation/validation;
- deterministic renderer routing without silent dependency installation;
- versioned paper-palette snapshots with SHA-256 lock, contract binding, thaw/revision, and cross-figure drift audit;
- raster sanity QC;
- PDF text/font/replacement-glyph QC;
- physical multi-panel alignment QC with an internal 1.5 pt default tolerance and explicit exemptions;
- PDF text-collision detection with optional marked QA overlay;
- contrast/perceptual color screening plus contract-level accessibility checks;
- complete figure manifests binding contract/palette/data/code/output hashes and environment metadata;
- reproducibility drift checking and portable output packaging.

The specialized biomedical/genomic adapters and reusable oncology/genetics/AI/clinical templates are the next layers; see [`docs/ROADMAP.md`](docs/ROADMAP.md).

## Install for development

```bash
python -m pip install -e '.[dev,qc]'
pytest
```

The core intentionally keeps specialized backends external. R/Bioconductor tools, `pyGenomeTracks`, Draw.io, Blender, and similar tools are not silently installed.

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
```

See [`docs/CLI.md`](docs/CLI.md) for the complete workflow and [`docs/QC.md`](docs/QC.md) for the meaning and limitations of each automated gate.
