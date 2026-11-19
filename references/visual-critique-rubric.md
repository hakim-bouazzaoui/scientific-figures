# Visual critique and iterative repair rubric

**Audience:** LLMs working on editorial figures (conceptual/review, mechanism, graphical abstract, process diagram) and humans reviewing them. Automated QC supports this process but cannot replace inspection. Aesthetic judgments are **advisory**; scientific distortion, untraceable data and material submission restrictions are not.

## Required review views

Inspect a **real render**, not just the SVG/XML source:
1. Whole composition at intended final physical size (print or screen), without zooming.
2. Every panel at normal size; inspect the actual image assets, symbols and labels.
3. Close view for text clipping, arrowheads, line joins and object overlaps.
4. Grayscale or color-vision-deficiency simulation if color is a primary encoding; assess label/shape redundancy.
5. Context-of-use mockup if available (single/double column, slide at viewing distance, graphical-abstract thumbnail).

For each actual defect, report **where**, **why it harms comprehension**, and **a specific revision**. Rerender after changes. Do not substitute generic praise or a list of prospective changes for fixes.

## Editorial review dimensions

| Dimension | Questions | Typical targeted repair |
|---|---|---|
| Scientific truth | Are entities/relationships exact? Do arrows imply unsupported causality? Is speculation labelled? | Change relationship shape/label, remove unsupported step, verify sources |
| Instant message | Can the main point be described after a brief glance? Where is eye drawn first? | Increase focal structural detail/contrast, simplify competing context |
| Semantics and form | Is it a genuine cycle, timeline, decision, spatial mechanism or comparison? | Replace erroneous ring/cards with a form that encodes the relationship |
| Reading path | Is first entry clear? Are branches/re-entries unmistakable? | Reorder, group, orient, simplify or label transitions |
| Biological location | Are cell/tissue/compartment/molecular relationships represented at the right abstraction level? | Use a localized illustration/structure instead of generic icons or boxes |
| Visual consistency | Do icons share a coherent style, viewpoint, geometry and detail? | Inspect/acquire alternate BioCartoon candidates; simplify/recolor eligible vector assets |
| Editorial restraint | Which titles, words, borders, arrows, shadows and icons can be deleted? | Remove duplication; move explanations to caption; replace framing with whitespace |
| Hierarchy/whitespace | Do main and secondary elements compete? Is there enough room around labels and junctions? | Resize/asymmetrically distribute; selectively mute background |
| Typography/lines | Are fonts, notation and stroke weights coherent and legible in final physical form? | Adjust at output size, rerender; do not just magnify a PNG |
| Accessibility | Do colors have redundant cues? Is the figure navigable without relying on hue alone? | Direct labels, distinct marks, explicit legend, correct contrast |
| Production | Are vectors/editable text preserved? Any clipping, wrong dimensions, missing assets/credits? | Repair exports, rerun audits, package provenance |

## Warning patterns that often make figures look generic or automatically generated

- Uniformly rounded cards; every card has the same decorative icon and heading even when content differs.
- Oversized empty central hub in a ring; too many radial spokes or arrows of unclear meaning.
- A "nice" palette that encodes nothing; too many equally prominent colors.
- Tiny annotation text intended to conceal an overcrowded design.
- Flat boxes describing a mechanism that would be clearer spatially (e.g. membrane/compartment).
- Decorative icons that reduce precision: generic human vs mouse silhouettes, ambiguous tissue pictograms.
- Mechanism arrows with inconsistent causal/temporal meaning.
- Large subtitles repeating what is obvious from the picture.
- An artificial sense of balance that makes a major result the same size as a minor setup.
- Extremely austere visuals with too little explanatory content or too few meaningful scientific features.

These are diagnosis prompts, **not prohibitions**. Some valid scientific figures need boxes, rings, direct subtitles or repeated shapes.

## Practical revise loop

### Round A — structural (do this before polish)
- Confirm content graph, meaning, overall reading path and chosen visual grammar.
- Test whether at least one substantial element could be removed or represented more clearly.
- Check the scientific authority of each connector/relationship.

### Round B — illustration and composition
- Inspect each visual asset at real size and replace mismatched icon families or biologically inaccurate depictions.
- Move/resize elements so density matches the inferential hierarchy, not a uniform grid.
- Verify meaningful whitespace and that paths do not cross labels or key structures.

### Round C — production
- Inspect final-size text, line/stroke widths, panel labels, edge clipping and vector fidelity.
- Run `scifig audit` plus relevant `scifig set audit`, `manifest` and `repro-check` when appropriate.
- Reopen the exported PDF/SVG/PNG, not only the original editable source.

### Round D — independent editorial question
Ask:
> If I removed the decorative styling, would this still communicate a meaningful scientific process, result, relation or contrast more clearly than a short list/table?

If **no**, redesign or convert to a non-figure. If **yes**, do not overpolish for the sake of extra revisions.

## Example critique: a development-to-monitoring process

**Brief:** development → locking → validation → deployment → monitoring, with change-management feedback.

**Weak outcome:** five equal rounded boxes on a colored ring, five line icons, huge center label, several redundant subtitles and a full circle implying every cycle restarts identically.

**Better solution:** keep development-to-monitoring order unmistakable; show locking as an explicit gate, validation as a check, monitoring as a continuing activity, and a **conditional** return from detected changes to controlled redevelopment/revalidation. A small arc or compact feedback connection may be more truthful than a complete symmetric ring. Favor selected icons only if they clarify a stage (e.g. validation/monitoring), with coherent line weight; use space rather than thick borders between stages. Explain change-control nuance in the caption if necessary.

**Scientific QC:** confirm whether a change truly requires retraining, re-locking, revalidation and/or redeployment; never create universal arrows that imply an unverified governance rule.

## Stop criteria and reporting

- **Cannot deliver as final**: wrong science, fabricated statistics/images, missing required sources, severe unreadability, invalid or prohibited submission format, unresolved essential licensing.
- **Needs editorial revision**: wrong/ambiguous reading path, mismatched visual idiom, busy labels, unclear hierarchy, decorative or semantically false arrows.
- **Advisory**: subjective preference for a specific font, exact shade, rounding or 1.5-pt alignment tolerance without scientific/readability impact.

At final handoff report: what was inspected, which material defects were repaired, any residual limitations, which file is editable and which is production-ready. Never claim “Nature quality” was objectively certified; no such universal test exists.
