# Internal design case study — solid-tumour NGS/AI review Figures 1–3

Reviewed on **2026-11-18** by inspecting repository SVG sources and full rendered PNGs. This is an **internal case study**, not a quality endorsement and not a journal submission profile. Artwork is *linked*, not copied or vendored into main.

## Source locations and history

The three review figures are on branch [claude/inspiring-bohr-btwu6t](https://github.com/hakim-bouazzaoui/scientific-figures/tree/claude/inspiring-bohr-btwu6t/figures/onco-ai-ngs), **not** main. See the [decision log](https://github.com/hakim-bouazzaoui/scientific-figures/blob/claude/inspiring-bohr-btwu6t/figures/onco-ai-ngs/README.md) and [legends](https://github.com/hakim-bouazzaoui/scientific-figures/blob/claude/inspiring-bohr-btwu6t/figures/onco-ai-ngs/LEGENDS.md). The repository's current branches and figures should be rechecked before modifying or reusing these sources.

- [Figure 1 v09 original SVG](https://github.com/hakim-bouazzaoui/scientific-figures/blob/claude/inspiring-bohr-btwu6t/figures/onco-ai-ngs/inputs/figure1_ngs_ai_review_v09.svg) → [Figure 1 v10 SVG](https://github.com/hakim-bouazzaoui/scientific-figures/blob/claude/inspiring-bohr-btwu6t/figures/onco-ai-ngs/fig1/finals/figure1_ngs_ai_review_v10.svg)
- [Figure 2 v08 original SVG](https://github.com/hakim-bouazzaoui/scientific-figures/blob/claude/inspiring-bohr-btwu6t/figures/onco-ai-ngs/inputs/figure2_ngs_ai_radial_v08.svg) → [Figure 2 v09 SVG](https://github.com/hakim-bouazzaoui/scientific-figures/blob/claude/inspiring-bohr-btwu6t/figures/onco-ai-ngs/fig2/finals/figure2_ngs_ai_radial_v09.svg)
- Figure 3 v02: [SVG](https://github.com/hakim-bouazzaoui/scientific-figures/blob/a3566972316e371df7d09bf42e97e048096b441d/figures/onco-ai-ngs/fig3/finals/figure3_ai_lifecycle_v02.svg) and [600-dpi PNG](https://github.com/hakim-bouazzaoui/scientific-figures/blob/a3566972316e371df7d09bf42e97e048096b441d/figures/onco-ai-ngs/fig3/finals/figure3_ai_lifecycle_v02_600dpi.png), committed [2026-10-04 17:42 UTC](https://github.com/hakim-bouazzaoui/scientific-figures/commit/a3566972316e371df7d09bf42e97e048096b441d).
- Figure 3 v04: [SVG](https://github.com/hakim-bouazzaoui/scientific-figures/blob/78ad1a99854880370d83741831fc395e3c3e626a/figures/onco-ai-ngs/fig3/finals/figure3_ai_lifecycle_v04.svg) and [600-dpi PNG](https://github.com/hakim-bouazzaoui/scientific-figures/blob/78ad1a99854880370d83741831fc395e3c3e626a/figures/onco-ai-ngs/fig3/finals/figure3_ai_lifecycle_v04_600dpi.png), committed [2026-10-04 18:28 UTC](https://github.com/hakim-bouazzaoui/scientific-figures/commit/78ad1a99854880370d83741831fc395e3c3e626a).
- v01 “ring of numbered nodes” and v03 “fluid ribbon” are mentioned as **rejected** in the decision log and Figure Contract. Their artwork was **not found in the inspected commits**; do not describe their actual rendered appearance as independently observed.
- GitHub branch history verified: the October 4 commits are the latest for the Figure 3 path on the available branch as of this audit. Later main changes were to the core toolkit and external-resource integration.

## Figure 1: remove content that distracts from the relationship

**Scientific question:** where do learning-based components augment a conventional NGS workflow?

The earlier version contained more separated contextual panels, including an integrated-biomarker block, panel headings, conventional comparators in a learning-method panel, and supplementary annotation. The revision merged alteration detection and derived biomarkers into a **single central block**, retained conventional tools in that workflow, and rebuilt the lower panel to organize DL/ML candidates by alteration domain and analytical use.

**Recorded effects:** 113 → 80 SVG text elements; 153 → 85 rectangle elements; height 102.9 → 90.8 mm, constant 180 mm width. The decision log explicitly documents removal of panel titles, a maturity row, footer/legend duplication and an unsupported AI-assisted interpretation module. The conventional tools for MSI/HRD were moved to the primary workflow instead of implying they were learned methods.

**What this teaches:** removing elements is a scientific act, not just a visual preference. Simplification was possible because the author checked what each remaining component **means** and where it belongs. Contextual icons (sample, reads, annotation) help anchor the workflow, while repeating generic icons on every label would not.

**Residual limitation:** the lower method table still contains long descriptions and tightly packed tool chips. Passing geometry checks does not prove readability at an actual 180-mm printed size for every audience.

## Figure 2: a radial diagram can be useful without decorative context

**Scientific question:** which analytical tasks and methods are compatible with each sequencing strategy?

The revision removed the overarching title, five context beads, an ornamental hub ring and an italic caveat intended for the legend. The central node became simply “Solid tumour sample”; four sequencing modalities radiate outward to specific analytical domains with DL, ML and conventional method chip patterns. Label language was harmonized with Figure 1.

**Recorded effects:** 90 → 70 SVG text elements; 177 → 142 rectangles; height 119.5 → 104.4 mm at constant width.

**What this teaches:** a **radial classification** is not necessarily a **cycle**. Here, the center and branches encode sample → assay → task compatibility, not repeated temporal transitions. Removing decorative radial details improves understanding while preserving a useful non-linear layout. Each methodological class remains distinguishable by text and line/fill style, not only color.

**Residual limitation:** the large radial footprint still imposes long links and substantial center whitespace. Reconsider a matrix/table when compact lookup is more important than the central “common sample” story. One recorded QC warning asks for confirmation of MSIsensor-RNA's method taxonomy; a visual pass cannot resolve scientific classification.

## Figure 3: the visually inspected v02 → v04 transformation

**Scientific question:** how does an AI-assisted NGS component move from development through validation to controlled clinical use, and how are monitoring-triggered changes handled?

- **v02 visually inspected:** three broad phase panels with light beige, blue and green backgrounds; a version lane beneath the details; a monitoring chart with a threshold and trigger; and a red conditional return. The monitoring illustration was informative, but its text was extensive and the pale phase fields occupied a large area. Phase headings were placed within the field.
- **v04 visually inspected:** neutral panels with more saturated colored header bands, better separation of heading from context; narrower figure (80.8 → 68.0 mm high at the same 180-mm width), shorter text, a more deliberate version-lane spine, a monitoring series with first point beyond the predefined upper limit as trigger, and a clearly labeled bottom rail for change assessment and revalidation/rollback.
- **SVG comparison:** text elements 61 → 51; rectangles 56 → 53; distinct 6-digit color tokens 26 → 21. Those counts are descriptive, not an aesthetic score.

The v04 commit records the actual design rationale: “panel model rebuilt for publication,” saturated phase headers on neutral fields, larger type, drift monitoring, explicit trigger and return rail. A *ring* and *ribbon* were tried earlier and rejected according to author notes, but their SVG/PNGs were not retained in the inspected Git history. **Do not extrapolate their visual defects from their names.**

**Scientific design lesson:** this lifecycle contains a **mostly forward, gated deployment process** plus a **conditional feedback loop**, not a series of equal recurring stages. The v04 diagram separates the different relationships spatially: candidate iterations → locked version → validation/deployment → monitoring → change assessment → return from the affected stage. This is more informative than an aesthetically circular infographic if a full circular repeat is not justified.

**Residual limitations:** even the improved v04 is dense for a conceptual overview; some long explanatory paragraphs belong in the caption. The illustrated monitoring time series is **schematic**, not observed patient/assay data, and should stay explicitly identified as such. The model/threshold/QC lock and change-management conditions must always be validated against the review text and intended use.

## QA: strong but distinct from editorial quality

The figure branch includes programmatic SVG composition, the editable per-component SVGs, Chromium-rendered text/contrast audits, Cairo/Chromium image-difference checks and 600-dpi review PNGs. The last QC reports state PASS for all three figures, with a taxonomy warning in Figure 2. This demonstrates substantial *technical QC*.

**Do not claim** that PASS establishes publication acceptance, artistic excellence, accurate scientific classifications, or human editorial sign-off. The published visual reference is a specific historical source of design decisions, not a mandatory aesthetic to copy.

## Actionable lessons for new agent prompts

1. **Preserve evidence, remove redundancy.** Remove a panel title or paragraph when the visual or caption already carries it, but never remove a scientifically necessary caveat.
2. **Model genuine relationships.** Distinguish radial taxonomy from circular time; one-way deployment with a conditional return from a true repeating cycle.
3. **Use selective illustration.** A single explanatory NGS/sample pictogram can add more than a repeated icon-per-card formula.
4. **Let visual asymmetry follow meaning.** The central detection module and monitoring result may need more space than setup steps.
5. **Make changes visible in an edit log.** Record the exact scientific/visual reason and compare before/after actual renders.
6. **Do not confuse code QA with art direction.** A mechanically clean diagram can remain too wordy, too sparse, or organized around an unhelpful metaphor.
7. **Before changing the canonical library, test principles on actual briefs.** Copy the analysis, not the historical colors, dimensions, assets or ornamental structure.

This case study supports [editorial illustration guidance](../references/editorial-illustration.md) and [visual critique rubric](../references/visual-critique-rubric.md) while preserving scientific review and user direction as the authority.
