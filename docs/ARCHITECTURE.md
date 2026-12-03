# Architecture

## Goal

Provide one stable entrypoint for figures used across manuscripts, talks, posters, reviews, and scientific teaching, while allowing specialized renderers to remain specialized.

The architecture is intentionally independent of ChatGPT, Codex, Claude, or another LLM. Agents consume the same repository contracts and produce the same project-local state.

## Layer model

```mermaid
flowchart TD
    Data["Data + experimental design"]
    Stats["scifig stats or external R (SciPy, statsmodels, lifelines)"]
    StatsJSON["Validated stats.json"]
    Contract["Figure Contract"]
    Select["Renderer selection + style layers (house, medium, domain)"]

    subgraph Backends["Execution backends"]
        Py["Python core (scifig.plots.*)"]
        RTools["R / Bioconductor"]
        GenTools["Genome tools"]
        Vec3D["Vector / 3D"]
    end

    Comp["Multi-panel composition (Fignimble)"]
    Audit["Rendered + statistical QC (scifig audit)"]
    Manifest["Per-figure manifest & package"]
    FigSet["Figure Set + cross-figure consistency"]

    subgraph Media["Target media derivatives"]
        Paper["Manuscript PDF / SVG"]
        Slides["Slides SVG / PNG -> optional PPTX"]
        Poster["Poster"]
        Web["Web"]
    end

    Data --> Stats
    Data --> Contract
    Stats --> StatsJSON
    StatsJSON --> Contract
    StatsJSON --> Py
    Contract --> Select
    Select --> Py
    Select --> RTools
    Select --> GenTools
    Select --> Vec3D
    Py --> Comp
    RTools --> Comp
    GenTools --> Comp
    Vec3D --> Comp
    Comp --> Audit
    Audit --> Manifest
    Manifest --> FigSet
    FigSet --> Paper
    FigSet --> Slides
    FigSet --> Poster
    FigSet --> Web
```

The Figure Contract, validated `stats.json`, and source data remain the scientific source of truth. Figure sets and medium-specific derivatives coordinate or re-present that information; they must not become hidden scientific transformation layers.

## Decoupled statistical engine and modular plotting primitives

Statistical inference is intentionally separated from figure rendering:

- **`src/scifig/stats/` & `src/scifig/stats_cli.py`**: wraps `scipy`, `statsmodels`, and `lifelines` via lazy imports (optional `[stats]` and `[survival]` extras) and emits schema-validated `stats.json` (`schemas/stats-result.schema.json`, mirrored in `src/scifig/resources/`). Mixed models (`lme4`/`glmmTMB`) and specialized omics analyses (`DESeq2`/`edgeR`/`limma`) import externally computed results into the same schema via `scifig stats validate --import-external`.
- **`src/scifig/plots/`**: modular, strictly zero-`pyplot` package (`core.py`, `annotations.py`, `experimental.py`, `clinical.py`, `genomics.py`) where every primitive renders onto an explicit Matplotlib `Axes` or `FigureBase` (using `subdivide_axes()` for multi-part layouts like Kaplan–Meier risk tables and estimation plots) so panels compose cleanly inside Fignimble `def draw(fig):` functions.
- **Statistical integrity QC (`audit_statistics_contract`)**: `scifig audit --contract ...` checks statistical provenance (`stats_sha256` drift), explicit error-bar labeling, mandatory explicit p-values in `survival`/`oncology`, multiple-testing corrections, pseudoreplication guards, and missing-data denominators under the `contract_statistics` report key.

## Style layers

Style is not a single global dictionary. Values resolve from several layers:

1. **scientific constraints** — e.g. diverging colormap centered on zero;
2. **paper palette** — stable identity of recurring methods/cohorts/states across figures;
3. **journal profile** — only when known/verified, otherwise explicitly estimated;
4. **medium profile** — manuscript, slides, poster, web;
5. **domain profile** — optional domain overlay such as `biomedical` (`styles/domain/biomedical.yaml`, mirrored in `src/scifig/resources/domain/biomedical.yaml`), plus clinical, genomics, imaging, ML, or schematic overrides;
6. **house profile** — default quantitative visual language;
7. **figure exceptions** — documented local changes.

The house profile preserves the visual language requested from `figures4papers`: Arial/Helvetica-like sans typography, strong axes, top/right spines removed for standard Cartesian quantitative panels, frameless legends, semantic blue/green/red/neutral palette, direct value annotation where useful, hatches/edges for redundant encoding, editable vector text, and high-resolution raster review output.

The profile is reimplemented here rather than importing upstream source because the upstream repository uses CC BY-NC 4.0. Similarly, the optional `biomedical` domain profile is clean-room authored without copying code or themes from `ggprism` (GPL-3.0), `ggpubr` (GPL-2.0), `prism-plot`, `tidyplots`, or `statannotations`.

## Renderer registry

`assets/render_registry.json` is the machine-readable routing layer. Every renderer declares:

- execution kind;
- supported figure types;
- default outputs;
- degree of style control;
- license/integration boundary where relevant;
- required QC hooks;
- adapter identity/status when an executable or planning adapter is available.

The registry is extensible: renderer-specific input contracts, version constraints, and new subtypes can be added without changing the provider-neutral Figure Contract architecture.

## Figure Contract

The Figure Contract precedes final rendering for nontrivial figures. It stores:

- main claim;
- five-second takeaway;
- manuscript Results question when applicable;
- target medium/venue;
- data sources, exclusions, and transformations;
- panel roles;
- renderer decision;
- style layers;
- statistics/accessibility/provenance;
- requested outputs and QC level.

The contract should remain proportional to the task. A simple single-panel plot does not need the same amount of metadata as a manuscript Figure 1.

## Paper palette

A paper-level palette is separate from a colormap:

- palette: identity of recurring semantic entities (method, treatment, cohort, state);
- colormap: mapping of an ordered numeric variable to color.

A palette can move between editable `draft` state and a reproducible `frozen` snapshot. `frozen` does **not** mean immutable forever. Final figure manifests can store the palette identifier and canonical SHA-256 so silent color drift is detectable; a deliberate visual revision is made by thawing, editing, snapshotting again, and re-binding affected figures.

## Multi-panel composition

Panel planning uses inferential roles rather than equal dashboard tiles. Typical roles include setup, representative example, primary quantitative result, control, decomposition, stratification, orthogonal validation, stress/boundary condition, and mechanism.

Comparable rendered plot areas should be audited in physical points. V1 uses 1.5 pt as a conservative default alignment tolerance, inspired by the rendered-geometry approach in `nature-skills`; this is a project QC default, not an official journal requirement.

## Figure sets and cross-figure orchestration

A Figure Set is a lightweight manifest referencing canonical Figure Contracts and, when available, their rendered outputs. It supports paper- or presentation-level checks without duplicating the scientific record.

Current cross-figure checks include:

- duplicate/missing Figure Contracts as integrity errors;
- paper-palette snapshot differences as advisory warnings;
- rendered font-family differences as advisory warnings;
- rendered median font-size differences among comparable figures as advisory warnings.

The purpose is to detect accidental drift, not to force every figure to look identical. Deliberate differences remain allowed.

## Medium profiles and derived media

The same scientific specification may produce multiple medium-specific renders:

- `manuscript`: physical journal width, compact but readable, vector master;
- `slides`: 16:9 context, larger type, reduced simultaneous information, transparent SVG/PNG where useful;
- `poster`: longer viewing distance, much larger type and simplified labels;
- `web`: responsive or fixed web asset, usually SVG/PNG.

A derivative records provenance back to the source contract/render spec. Medium derivation may change canvas, typography, density, legend placement, transparency, or export format. It must not silently change source data, exclusions, transformations, statistical analysis, or the scientific claim.

For core Matplotlib templates, V1 applies the derivative canvas, medium font sizing, and transparency at render time. It does not resize an already-rendered manuscript image.

Never use DPI as a substitute for correct physical design.

## PowerPoint delivery

PowerPoint-oriented derivatives are generated from the same slide render specification:

- SVG for scalable/editable use when supported by the presentation software;
- transparent PNG as a robust fallback.

An optional `python-pptx` layer can compose PNG/JPEG assets into a `.pptx`. The `.pptx` is an output artifact, not the scientific source of truth; reproducibility should still trace back to the Figure Contract, render spec, data, and renderer.

## Caption and alt-text artifacts

Caption and alt-text generation is intentionally conservative. It may summarize the contract claim and panel purposes, but it must not invent:

- sample sizes;
- exclusions;
- p-values;
- confidence intervals;
- statistical methods;
- biological mechanisms or effects absent from the verified analysis.

Generated text remains a draft until scientific details are completed from the verified analysis.

## Journal profiles

Journal profiles distinguish `estimated` from `verified` requirements. A profile may only become `verified` when it records:

- at least one current official/user-provided source;
- an explicit access date;
- explicit requirements extracted from that source.

Remembered conventions or generic journal expectations must not be silently promoted to verified requirements.

## QC stages

### Draft

- input dimensions/types;
- deterministic render succeeds;
- expected outputs exist and are non-empty;
- obvious empty/near-empty raster detection;
- basic hashes.

### Review

Draft plus:

- final plot-area geometry;
- text minimum size and clipping;
- text/shape collision review;
- colorbar spacing;
- semantic color consistency;
- contrast and color-blind/redundant encoding review;
- panel-by-panel visual inspection at final size;
- optional figure-set consistency review.

Visual/style findings are advisory by default. Use strict mode only when a deliberately rigid final reproduction gate is desired.

### Final

Review plus:

- journal requirements verified or explicitly marked unverified;
- reproducible paper-palette snapshot where a paper palette is used;
- data/code/output hashes;
- external asset attribution/license manifest;
- environment/version record;
- caption/alt text where required;
- final reproducibility package.

## External integrations

External tools are adapters, not vendored forks. This limits license coupling and lets each scientific tool retain its native strengths.

The Blender integration is delegated to `hakim-bouazzaoui/viz-bio-cell-mol`, whose DATA/MODEL/ILLUSTRATION and scientific-validation rules remain authoritative for those scenes.
