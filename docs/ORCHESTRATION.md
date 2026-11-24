# Paper and presentation orchestration

V1.3 coordinates multiple figures and medium-specific derivatives without changing the underlying scientific claim, data, exclusions, transformations, or statistical analysis.

## Figure-set manifest

Create one set from existing Figure Contracts:

```bash
scifig set init paper-main \
  .scifig/figures/fig1/contract.yaml \
  .scifig/figures/fig2/contract.yaml \
  --purpose manuscript \
  --output fig1=results/fig1.pdf \
  --output fig2=results/fig2.pdf \
  --out .scifig/figure-set.json
```

Audit cross-figure consistency:

```bash
scifig set audit .scifig/figure-set.json --root .
```

The cross-figure audit is deliberately advisory for visual consistency. It can warn about different paper-palette snapshots, rendered font-family drift, or median font-size drift across comparable figures. Missing contracts are integrity errors; typography and palette differences are not automatically treated as scientific failures.

## Medium derivatives

A derivative is generated from an existing Figure Contract and render spec. It preserves scientific content and changes the presentation layer.

```bash
scifig derive \
  .scifig/figures/fig2/contract.yaml \
  .scifig/figures/fig2/render.yaml \
  --purpose slides \
  --out-dir derivatives/fig2-slides
```

For Matplotlib templates, the generated render plan applies the derivative canvas, medium typography, and transparency at render time. It does not merely rename the output or enlarge a manuscript raster.

### PowerPoint bundle

```bash
scifig derive \
  .scifig/figures/fig2/contract.yaml \
  .scifig/figures/fig2/render.yaml \
  --purpose slides \
  --powerpoint \
  --out-dir derivatives/fig2-ppt
```

This creates two render specs from the same scientific specification:

- editable/scalable SVG for PowerPoint when the local PowerPoint version handles it well;
- transparent PNG as a robust fallback.

The PowerPoint derivative remains a re-render. It is not a resized screenshot of the manuscript figure.

## Optional PPTX-native composition

Install only when needed:

```bash
python -m pip install -e '.[pptx]'
```

Then compose one or more already-rendered PNG/JPEG figures into widescreen slides:

```bash
scifig pptx derivatives/fig1-ppt/figure.png derivatives/fig2-ppt/figure.png \
  --title "Figure 1" \
  --title "Figure 2" \
  --out figures.pptx
```

The PPTX layer is intentionally optional. The scientific source of truth remains the Figure Contract + render spec + source data, not the PowerPoint file.

## Caption and alt-text drafts

```bash
scifig text .scifig/figures/fig2/contract.yaml \
  --out .scifig/figures/fig2/text-artifacts.json
```

These are conservative scaffolds. The tool does not invent sample sizes, p-values, confidence intervals, exclusions, or statistical methods. The generated artifact explicitly remains incomplete until the verified analysis details are supplied.

## Journal profiles

Initialize an unverified profile:

```bash
scifig journal init "Nature Genetics" --out .scifig/journals/nature-genetics.json
```

A profile can only be marked `verified` when official guidance sources, an access date, and explicit requirements are supplied:

```bash
scifig journal verify .scifig/journals/nature-genetics.json \
  --source "OFFICIAL_SOURCE_URL_OR_REFERENCE" \
  --accessed-at 2026-09-24 \
  --requirements-json verified-requirements.json
```

The repository never self-promotes an estimated journal profile to verified status based on remembered or inferred requirements.

## Optional animated decks and scientific illustration assets

For presentations where motion explains results or biological processes, optionally hand off the slide narrative and validated scientific assets to [Manimble](EXTERNAL_RESOURCES_MANIMBLE_BIOCARTOON.md). Keep the source data/Figure Contract in `scientific-figures`, the editable Python/Manim Slides deck in its project, and exported PDF/PPTX/MP4 as derivatives. Do not confuse `manimbler` package conversion (MP4/PDF/HTML) with the graphical app's PowerPoint/Keynote export. Manimble PowerPoint export preserves ordinary editable text selectively, not native animation and every graphical element.

Use BioCartoon artwork only after checking the individual icon and registering provenance and license, whether the asset was inserted in Manimble, Draw.io, BioCartoon's editor, or a different renderer.

## Design rule

Orchestration must not become a hidden transformation layer. A manuscript figure, slide derivative, web derivative, and PowerPoint derivative may change canvas, typography, density, legend placement, or transparency, but any scientific transformation must remain explicit in the Figure Contract/data pipeline.


## Journal presets and multipanel composition

Use `scifig journal list` and `scifig journal resolve NAME --out PROFILE.json` to seed estimated profiles from Fignimble and compatible local extensions. Continue using the explicit verification workflow above. See [Fignimble integration](FIGNIMBLE_INTEGRATION.md) for journal derivatives and source-preserving review.
