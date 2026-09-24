# scientific-figures

`scientific-figures` is a renderer-agnostic, LLM-agnostic toolkit for producing reproducible scientific figures for manuscripts, presentations, posters, and related scientific communication.

The project separates four concerns that are often mixed together:

1. **scientific intent** — what the figure must establish;
2. **visual system** — typography, color, axes, layout, panel hierarchy, and export conventions;
3. **renderer selection** — Matplotlib, R/Bioconductor, pyGenomeTracks, pyCirclize, Draw.io, Blender, or another specialized backend;
4. **quality control** — data/provenance checks, rendered geometry, typography, accessibility, and reproducibility.

## Design principles

- Scientific correctness is more important than visual polish.
- The default quantitative house style is a clean reimplementation of conventions observed in `ChenLiu-1996/figures4papers`; no upstream code or prose is vendored.
- Multi-panel figures are organized as scientific arguments, not dashboards.
- A paper can freeze one semantic palette so recurring methods, cohorts, treatments, states, and outcomes keep the same visual identity across all figures.
- Manuscript, slide, poster, and web outputs are rendered from the same data/specification but use different medium profiles; a slide figure is not merely an enlarged manuscript raster.
- Specialized scientific software remains specialized. This repository orchestrates it rather than reimplementing it.
- Every external asset and every nontrivial transformation must be traceable.
- Agent instructions and project state are provider-neutral so the same repository can be used from ChatGPT, Codex, Claude, Cursor, or another capable agent.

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

See [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) for the detailed design, [`references/house-style.md`](references/house-style.md) for the visual defaults, and [`docs/REFERENCE_SOURCES.md`](docs/REFERENCE_SOURCES.md) for the reviewed upstream resources.

## Current V1 scope

The first implementation includes:

- a real Python style/export/layout library under `src/scifig/`;
- the publication palette and conventions used by the default house profile;
- physical-point panel-label placement;
- renderer registry metadata;
- an LLM-agnostic skill entrypoint;
- a Figure Contract schema;
- documentation for specialized biomedical renderers and licensing/provenance;
- a staged QC model (`draft`, `review`, `final`).

Specialized adapters and figure templates are added incrementally after the core contracts are stable.

## Install for development

```bash
python -m pip install -e '.[dev,qc]'
pytest
```

The core package intentionally keeps dependencies small. R/Bioconductor tools, `pyGenomeTracks`, Draw.io, and Blender are external integrations and are not silently installed.
