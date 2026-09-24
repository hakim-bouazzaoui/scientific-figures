# Default quantitative house style

The default style is a clean implementation of design conventions observed across `ChenLiu-1996/figures4papers`. The upstream repository remains the visual reference; this project does not copy its source code.

## Typography

Default family stack:

```text
Arial -> Helvetica -> DejaVu Sans -> sans-serif
```

Practical scale:

- compact manuscript analytic panels: base 15–16 pt before physical resizing;
- general core default: 16 pt;
- large comparison/bar panels: about 24 pt base with larger labels where the canvas is intentionally wide;
- use a consistent family within one figure;
- preserve editable SVG text.

A target journal's physical-size requirements override these script-level sizes. Always inspect the actual final-size output.

## Axes

For ordinary Cartesian quantitative figures:

- remove top/right spines;
- default axis line about 2.5 pt;
- compact figures about 2 pt;
- large comparison figures can use about 3 pt;
- use visible ticks and direct axis labels rather than decorative gridlines;
- legends are frameless.

Do not apply this mechanically to image panels, polar/radar plots, maps, genome browsers, or schematics.

## House palette

| Role/name | Hex |
|---|---|
| blue_main | `#0F4D92` |
| blue_secondary | `#3775BA` |
| green_1 | `#DDF3DE` |
| green_2 | `#AADCA9` |
| green_3 | `#8BCF8B` |
| red_1 | `#F6CFCB` |
| red_2 | `#E9A6A1` |
| red_strong | `#B64342` |
| neutral | `#CFCECE` |
| highlight | `#FFD700` |
| teal | `#42949E` |
| violet | `#9A4D8E` |

Additional neutrals used by the project are `#767676`, `#4D4D4D`, `#272727`, and concept gray `#6F6F6F`.

Default semantics are a starting point, not biology:

- focal/key method: blue;
- related positive/improvement family: green;
- comparator/contrast family: red/pink;
- background/baseline: neutral gray.

If red/green already has biological meaning (for example loss/gain, responder/non-responder, direction of effect), biology wins. Freeze an explicit paper semantic palette rather than forcing the default roles.

## Bars and categorical comparisons

- strong black edges can sharpen categorical separation;
- hatch patterns are useful as redundant print/grayscale encodings;
- alpha variation of one hue is appropriate for ordered ablation/completeness when it does not imply a numeric color scale;
- direct values above/inside bars are appropriate when exact numbers are central and remain readable;
- a dedicated legend panel is acceptable in complex composites;
- removing x tick labels is acceptable only when titles/legend carry category identity clearly.

### Axis limits

Do not copy the practice of automatically tightening y limits without a scientific check. The figure contract should choose an axis policy:

- `zero_baseline` — generally preferred for magnitude bars;
- `bounded` — e.g. probability 0–1;
- `data_range` — trends/comparisons when zero is not the meaningful reference;
- `log` — multiplicative scales;
- `manual` — justified scientific range.

A final audit should flag non-zero-baseline bars unless the contract records why that encoding is appropriate.

## Lines and uncertainty

- usually keep 2–4 primary curves per axis;
- line widths around 2–3 pt for standard quantitative panels;
- use restrained uncertainty fills, commonly low alpha;
- label the uncertainty type (SD, SE, CI, quantile, etc.); never show an unlabeled ribbon as generic certainty.

## Heatmaps

- choose the colormap according to data semantics rather than house colors;
- for diverging data, define the meaningful center explicitly;
- annotation text should switch light/dark according to cell luminance;
- do not normalize rows/columns silently: preprocessing is scientific data transformation and must be recorded.

## Concept figures

Conceptual panels can be lighter than performance/comparison plots:

- thinner lines;
- lower alpha for context/manifold/background points;
- arrows only when their relation is defined;
- reduced axis/tick emphasis where coordinates are not the message.

## Layout

Wide figures are allowed when needed. Large upstream examples use intentionally extreme ratios rather than squeezing metrics into a conventional small canvas. The relevant rule is final readability, not a fixed `figsize`.

Use dedicated axes for legends, titles, or annotations when that preserves equal plot-area geometry across data panels.

## Export

Default final bundle for a quantitative manuscript figure:

- PDF vector master;
- SVG editable vector master when supported;
- PNG review image at 300 dpi;
- 600 dpi raster only when a dense panel or target requirement justifies it.

Vector output still requires final-size font and line inspection.
