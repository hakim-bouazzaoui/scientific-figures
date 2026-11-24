# Multi-panel evidence architecture

This reference adapts general principles from the reviewed `nature-figure` workflow without treating them as official Nature requirements.

## One main question

A main manuscript figure should normally answer one Results-level scientific question. A collection of plots about the same dataset is not automatically a coherent figure.

Write the question before deciding the grid.

## Panel roles

Assign each panel a distinct role, for example:

- `setup` — experiment/cohort/model context;
- `representative` — example image/trajectory/case;
- `primary` — decisive quantitative evidence;
- `control` — baseline or negative/positive control;
- `decomposition` — explain where the main effect arises;
- `stratification` — subgroup or conditional structure;
- `validation` — orthogonal evidence;
- `stress` — perturbation/robustness test;
- `boundary` — failure case or domain limit;
- `mechanism` — supported mechanistic relation;
- `summary` — compact synthesis.

If two panels have the same inferential role and one can be removed without weakening the argument, consider merging or moving one to supplementary material.

## Evidence progression

Useful sequences include:

```text
setup -> decisive comparison -> distribution/residual -> decomposition -> boundary
```

or

```text
global pattern -> quantified effect -> relation -> structural/mechanistic context -> representative example
```

The correct sequence depends on the Results argument.

## Space allocation

Panels do not need equal area. A primary quantitative panel may deserve more space than a setup schematic or a narrow control.

However, panels intended for direct comparison should have matched plot-area sizes/scales when scientifically appropriate.

## Labels

Use small, bold, upright lowercase panel letters by default for manuscript composites. Place them with physical point offsets rather than arbitrary axes fractions when possible.

## Shared elements

Prefer shared legends/colorbars when panels genuinely share semantics. Do not merge legends merely to reduce space if the scales differ.

A semantic category must not silently change color from panel to panel.

## Geometry QC

After final layout draw, record plot-area rectangles in physical points.

V1 default tolerance for comparable shared edges, widths/heights, repeated gutters, and panel-label anchors: **1.5 pt**. This is a project QC threshold inspired by an upstream implementation, not an official publication rule.

Asymmetric hero panels, insets, and colorbars can be excluded only with an explicit reason. Do not increase the global tolerance to hide one intentional exception.

## Final review

Inspect:

- every panel individually at final size;
- complete figure at final size;
- panel hierarchy and reading order;
- alignment and gutters;
- color semantics;
- text/collision/clipping;
- uncertainty and denominators;
- whether the figure actually supports its stated claim.


## Composition backend

Prefer Fignimble for heterogeneous and quantitative manuscript composites; see [workflow](../docs/FIGNIMBLE_INTEGRATION.md). Preserve native plot dimensions and stable panel IDs; use imported vectors only when a native panel is impractical. Inspect both final figure and individual panels.
