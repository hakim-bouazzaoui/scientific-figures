# Visual foundations

This document distills project rules informed strongly by Nicolas P. Rougier's *Scientific Visualization: Python + Matplotlib*. The text here is independently written; the book itself is CC BY-NC-SA 4.0.

## Typography is geometry

Typography is part of the scientific figure, not an afterthought.

- Use a coherent family stack across labels, ticks, annotations, and legends.
- Evaluate type at the final physical size.
- Mathematical typography may require a compatible math font or TeX, but do not enable TeX merely for appearance if it harms portability.
- On images or dense heatmaps, preserve contrast without hiding data. A thin text outline can be preferable to a large opaque text box.

## Color

### Qualitative identity vs numeric colormap

Keep two concepts separate:

- **semantic palette**: stable identity of categories/methods/cohorts/states;
- **colormap**: mapping from a numeric variable to color.

Do not use a qualitative palette as a continuous colormap.

### Colormap type

- sequential: ordered magnitude with one directional progression;
- diverging: signed/deviation quantity around a meaningful center;
- cyclic: periodic variables such as phase/angle;
- qualitative: unordered categories.

For asymmetric negative/positive ranges, use an explicit center such as Matplotlib `TwoSlopeNorm` rather than letting zero fall at an arbitrary colormap position.

### Perception

RGB/sRGB numerical interpolation is not automatically perceptually uniform. Prefer established perceptually designed colormaps or perceptual color-space interpolation when constructing a new continuous scale.

Transparency is an encoding decision. Overplotting transparent marks changes apparent density; that can be useful but should be intentional.

## Layout

A figure has constraints at several levels: figure aspect, axes aspect, data range, labels, colorbars, legends, and physical output dimensions. Over-constraining all of them can produce unstable layout.

Use explicit grids (`GridSpec`, `subplot_mosaic`, patchwork/grid equivalents) for complex composition. Reserve dedicated layout cells for titles, legends, or colorbars when that maintains equal data-panel geometry.

## Coordinate systems and transforms

Do not position critical labels with arbitrary axes fractions when panels may have different shapes.

Prefer physical point offsets for elements whose visual distance should remain fixed. In Matplotlib, combine axes/data transforms with `ScaledTranslation` or blended transforms.

Examples:

- panel letter: axes corner + fixed point offset;
- annotation aligned to a data x position but fixed below the x axis: x in data coordinates + y in axes/physical coordinates;
- externally placed labels: use explicit transforms and `clip_on=False` only when justified.

## Final-size principle

A plot that looks good in an interactive notebook can fail in a 90 mm journal column or on a projected slide. Design and inspect in the target context.
