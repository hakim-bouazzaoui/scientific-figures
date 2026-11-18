# Editorial-quality scientific illustration

Purpose: help an LLM make editorial decisions **before** choosing SVG coordinates or a renderer. Use for review figures, conceptual schematics, mechanisms, workflows, graphical abstracts and explanatory multi-panel figures. For data plots also read `references/visual-foundations.md` and `references/multipanel.md`.

This is **editorial guidance, not a journal style sheet**. The source hierarchy is: exact science and evidence > user brief > verified venue requirements > intended audience/medium > design references > house style. Nature Reviews illustration guidance and Nature research figure specifications apply to different types of content; do not mix their numerical requirements. See `docs/EDITORIAL_REFERENCE_ATLAS.md`.

## 1. Classify the communication task

- **Data figure:** maps observations to marks and scales. Require identifiable inputs, units, denominators, uncertainty, transformations and reproducible rendering.
- **Explanatory review diagram:** synthesizes known processes, states, structures or relationships. Require source-backed claims and explicit distinction between evidence and hypothesis.
- **Research graphical abstract:** foregrounds one finding and its context rather than reproducing the whole paper.
- **Multi-panel research figure:** multiple pieces of evidence for one Results-level question; panel sizes follow inferential importance.
- **Image/structure figure:** experimental images or actual molecular structures remain source data; do not replace them with invented illustration.

Do not turn a list of concepts into a pseudo-figure with an icon in every box. A table or concise list can be more appropriate.

## 2. Write a visual proposition before laying out

Record, in one or two sentences:
1. What must a reader understand after a quick look?
2. Which relationships make the image necessary?
3. Which facts are fixed, uncertain, inferred or illustrative?
4. What is the natural reading order and first focal point?
5. Which details can move to the caption without losing meaning?

Create a minimal semantic graph: **objects**, **relations**, **direction**, **compartments/time**, **conditions**, **annotations**, **evidence**. Differentiate causal arrows, temporal transitions, association lines, feedback and illustrative motion; never use one generic arrow for all of them.

## 3. Select the visual grammar, not the fashionable shape

| Meaning in source | Prefer | Avoid |
|---|---|---|
| Explicit repetition/feedback | Ring, open loop, cyclic pathway with clearly labelled return | Circular layout for merely ordered stages |
| One-way sequence | Left-to-right or top-to-bottom stages | Ring with false recurrence |
| Subcellular mechanism | Spatial compartments, membranes and located molecular actors | Equally sized boxes that hide location |
| Inputs to inference to output | Process flow or layered architecture | Repeated decorative network nodes |
| Comparison of two mechanisms | Consistent split view / matched anatomy | Different icon scales, noncomparable viewpoints |
| Evidence progression | Asymmetric multi-panel with primary result dominant | Equal-card dashboard |
| Intervention/decision | Explicit branch and condition | Unlabelled crossing arrows |
| Multidimensional omics | Specialized encoded plot, e.g. ComplexHeatmap/oncoprint | A complex chart redrawn as icons |
| Longitudinal course | True common time axis, events with provenance | Pseudo-timeline without dates or ages |

**Circular rule:** use a closed circle only when science explicitly describes recurrence. When cycles contain both forward stages and a conditional change-control return, use an **open primary trajectory plus a modest, clearly labelled feedback connection** if this is more truthful than a complete ring. Never fill the center merely to occupy it.

Sketch two meaningfully different candidate compositions for complex briefs (e.g. mechanism-in-context vs process flow). Choose by evidence fit, reading path and available physical size. Do not mechanically produce three variants for a small revision.

## 4. Apply visual editing

Nature's conceptual-illustration guidance explicitly prioritizes hierarchy, visual editing, clarity and accessibility. Ask during each iteration:

- What is the focal action? Is it actually the first thing seen?
- What information is missing that changes the scientific claim?
- What can be removed without weakening comprehension?
- Which labels/phrases are repeated in text and diagram?
- Which icons are only decoration?
- Could two arrows be collapsed into a single, unambiguous relation?
- Does the figure genuinely show a process, not a color-coded list?

Use line weight, spatial proximity, shape/detail and restrained saturation to distinguish focus from context. Neutral context does not mean uniformly pale or low contrast. Important structures may be large and detailed; minor context may be simplified. Preserve meaningful color conventions in a discipline.

## 5. Prevent common synthetic-looking compositions

These patterns are **warning signs, never automatic bans**:

- identical rounded rectangles for every concept regardless of meaning;
- uniform-size cards and excessive internal padding;
- bright/pastel rainbow category assignments without semantics;
- glossy gradients, large shadows, glowing outlines and ornamental dot constellations;
- one pictogram per label when text alone is clearer;
- arrows from every object to every other object;
- redundant headings and explanatory subtitles repeated verbatim;
- all elements equally saturated and detailed, with no focal point;
- generic human/cell/DNA icons unrelated to the biological claim;
- overcentralized circular diagrams with a giant title in the center;
- inconsistent illustration traditions in one composition (3D rendered organelle next to thin-line cartoon, unrelated perspectives).

Do not overcorrect into sterile minimalism. A scientifically informative scene may require recognizable organelles, localized structures or a more natural illustrated geometry. Prefer **selective realism and selective simplification** over uniform schematic abstraction.

## 6. Typography, annotation and layout

- Use a compact editorial vocabulary; move narrative explanation into the legend/caption.
- Keep scientific symbols, nomenclature, italics, superscripts/subscripts, arrows and direction conventions correct.
- Establish one clear type hierarchy; panel letters remain distinct from headings and labels.
- Judge text and strokes in the **actual final physical size**, not only in the editable canvas.
- Use labels adjacent to the thing they identify where possible; crossing leader lines create ambiguity.
- Reserve whitespace between meaningful groups, not equal padding around everything.
- Use consistent border/arrow/stroke systems unless the differences encode a real relationship.
- Use vector masters and editable text when the venue permits; export a raster preview for inspection.
- Never import a journal-specific 5–7 pt recommendation into another venue or to a review figure without verifying context.

## 7. Asset-first, but composition-led

For genuinely useful biomedical illustrations, search BioCartoon's **upstream** catalogue first:

```bash
biocartoon search "mitochondrion" --icons --no-sql --json
biocartoon get <ID> --json
# Inspect the candidates, license and vector/raster artwork first
scifig assets biocartoon-acquire <ID> --used-in fig_id
```

BioCartoon indexes material from multiple libraries; icon styles and licenses can differ within one search. Check identity, biological context, view/perspective, line weights, color, granularity, SVG editability, author, license and modifications. Prefer coherent asset families. Recolor or simplify editable SVG **only** when scientifically safe and compatible with the asset license.

Compose with original vector geometry and labels; use Matplotlib/R/genomic renderers for real data and the external `viz-bio-cell-mol` workflow for structural/3D needs. Manimble is optional for scientific slide animation. BioCartoon is **not** itself a renderer or an excuse to add decorative icons. Continue without it if no suitable asset exists.

For a schematic that combines biological pictograms and AI infrastructure, keep the biological images localized to the biological entities; algorithms, data, cohorts and decisions are often clearer as designed vector symbols.

## 8. Image and generative-AI integrity

- Never create, replace, enhance or alter primary observed images (microscopy, blots, pathology, radiology, patient images) with general generative image tools.
- Never depict inferred molecular architecture as an observed structure or invent a pathway interaction.
- If the venue has an AI-art policy, verify it **before** selecting generation tools. Elsevier's currently published guidance permits limited AI-supported explanatory art with disclosure but prohibits general-purpose generative image tools for graphical abstracts; it requires reproducible data visualizations from underlying data and disallows AI alteration of primary research imagery. These restrictions are venue-specific and may change.
- Keep provenance, prompts/tools/versions and any required author disclosures. Third-party artwork references are inspirations only; copying, tracing or rebuilding their protected composition may require permission.

## 9. Finish by inspecting, not by declaring success

1. Render a draft using the appropriate renderer(s).
2. Inspect the entire figure at final size, then each panel/label at 100%.
3. Run the relevant `scifig audit` checks.
4. Conduct an editorial pass following `references/visual-critique-rubric.md`.
5. Make concrete edits and rerender, rather than merely listing recommendations.
6. Check source-backed claims and asset provenance once more.
7. Deliver editable source + production vector + review raster (as appropriate), with limitations disclosed.

**Stop condition:** a reviewer can identify the main message, navigate relationships, decode every mark, and find the required scientific qualifications; the rendered file is legible and editable as needed. Technical checks alone do not establish editorial quality.
