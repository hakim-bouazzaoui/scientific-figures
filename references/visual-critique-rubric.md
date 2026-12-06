# Visual critique and iterative repair rubric

**Audience:** LLMs working on editorial figures (conceptual/review, mechanism, graphical abstract, process diagram, multi-backend plates) and humans reviewing them. Automated QC (`scifig audit --editorial --check-parity --strict`) catches objective structural, typographic, portability, and parity defects, but **never replaces final-size visual inspection**. Scientific distortion, untraceable data, placeholders, duplicate SVG IDs, and submission violations are blocking; purely aesthetic choices remain advisory unless they impair comprehension.

## Required review views

Inspect a **real rendered 300-DPI PNG** (not just SVG/XML source):
1. Whole composition at intended final physical size (single or double column), without zooming.
2. Every panel at normal size; inspect actual data geometries, biological assets, symbols, and labels.
3. Close view for text clipping, arrowheads, miter/round line joins, halo artifacts, and object overlaps.
4. Grayscale or color-vision-deficiency simulation when color encodes groups; verify redundant label/shape/pattern cues.
5. Cross-format check comparing the SVG master, vector PDF, and 300/600-DPI PNG (`scifig audit fig.svg fig.pdf fig.png --editorial --check-parity --strict`).

For each actual defect, report **where**, **why it harms comprehension**, and **a specific revision**. Rerender after changes. Do not substitute generic praise or a list of prospective changes for fixes.

## Editorial & anti-LLM-tic review dimensions

| Dimension | Questions | Automated `scifig.qc` hook | Typical targeted repair |
|---|---|---|---|
| Scientific truth | Are entities, counts, and relationships exact? Do arrows imply unsupported causality? Is speculation labelled? | `audit_statistics_contract`, runtime conservation checks (`ggalluvial-r`) | Fix relationship/counts, remove unsupported step, verify `stats.json` |
| Panel label hygiene *(anti-LLM-tic)* | Are panel labels standalone bold letters (`a`, `b`, `c`) painted above all panels—with zero inline banner titles? | `panel_letter_with_title` (`--editorial`), `panel_letter_occluded` (always-on) | Remove banner text (`A. Cohort...` -> `a`); paint root letters last |
| Structural whitespace *(anti-LLM-tic)* | Are panels separated by calibrated gutters rather than full-canvas divider rules or uniform rounded card mosaics? | `decorative_divider_line`, `uniform_rounded_cards` (`--editorial`) | Delete slate divider lines and repeated card borders; use `gap_mm` whitespace |
| 2-hue + neutral ink restraint *(anti-LLM-tic)* | Does the figure use neutral slate ink plus at most 2 primary accent hues unless the science demands more categories or a perceptual colormap? | `audit_color_set` (contrast & Delta-E) | Demote context series to slate neutrals (`#475569`/`#CBD5E1`); freeze 2-hue accents |
| Typography & watermark hygiene *(anti-LLM-tic)* | Zero em-dashes (`—`), space-padded `·`/`|`/`--`, ASCII arrows (`->`), placeholders (`TBD`), or external tool watermarks? | `llm_typography_tic`, `placeholder_text` (error), `tool_watermark` (always-on) | Replace `—` with `–`/punctuation, `->` with `→`/vector arrow, strip watermarks |
| 2D orthographic icon coherence | Do all icons share one flat 2D thin-line grammar, stroke weight, and optical `ink_bbox` centering (no 3D/isometric mix)? | Visual inspection + `scifig assets audit` | Replace mismatched clip-art with `scifig.compose.icons` or harmonized BioCartoon SVGs |
| Instant message & reading path | Can the main point be read in 3 seconds? Is entry point and branch order unambiguous? | Visual inspection | Increase focal contrast, reorder/align along Swiss outer grid |
| Semantics and form | Is it a genuine cycle, linear workflow, laminar cohort flow, spatial mechanism, or comparison? | Visual inspection | Replace erroneous ring/cards with `ggalluvial-r`, `consort-r`, `drawio-vector`, or spatial context |
| Hierarchy & whitespace | Do primary evidence panels outweigh setup panels? Is there breathing room around junctions and labels? | `geometry_manifest` (`<= 1.5 pt` alignment) | Allocate larger area to primary evidence; selectively mute background context |
| Vector portability & parity | Zero CSS `light-dark()`/`var(--)`, duplicate SVG IDs, opaque nested backgrounds, unscoped `.svglite` CSS, or SVG/PDF/PNG drift? | `svg_unsupported_css`, `duplicate_svg_ids` (error), `nested_svg_opaque_bg_rect`, `unscoped_svglite_css`, `parity_*` (`--check-parity`) | Pass panels through `scifig.compose` DOM normalization and re-export |
| Accessibility & fonts | Are TrueType fonts embedded (`Arial`/`Liberation Sans`), `>= 5.5–6 pt`, non-colliding, with redundant non-color cues? | `font_not_embedded`, `text_collision`, `journal_font_too_small`, `color_only_encoding` | Embed TrueType fonts, adjust at physical mm size, add direct labels/shapes |

## Hard anti-LLM-tic red flags (fix before final delivery)

Treat these recurring LLM-generated failure modes as immediate repair targets:

1. **Inline panel title banners** (`A. Patient Stratification`, `Panel b) Overview`) instead of standalone bold panel letters (`a`, `b`, `c`) whose details live in axis labels and the caption (`panel_letter_with_title`).
2. **Decorative divider rules** (horizontal or vertical muted gray lines spanning the canvas to separate panels instead of Swiss whitespace gutters — `decorative_divider_line`).
3. **Uniform rounded card mosaics** (three or more identical light-filled stroked rounded rectangles with icon + heading + bullet text regardless of underlying biology — `uniform_rounded_cards`).
4. **Rainbow / decorative palettes** assigning 5+ saturated hues to sequential steps or cosmetic boxes instead of neutral slate ink + 1–2 meaningful accent hues.
5. **LLM punctuation and unfinished text tics**: em-dashes (`—`), space-padded middle dots (` · `) or pipes (` | `) or double hyphens (` -- `), ASCII arrows (`->`, `=>`), placeholders (`TBD`, `TODO`, `[insert ...]`), and unstripped external tool watermarks (`tool_watermark`).
6. **Mixed icon idioms**: placing 3D/isometric glossy clip-art next to flat 2D orthographic thin-line diagrams, or centering asymmetric icons by outer `viewBox` instead of optical `ink_bbox`.
7. **Broken vector composition artifacts**: un-resolved CSS `light-dark()`/`var(--)` turning dark in Cairo/PDF, opaque white rectangles inside nested `svglite` panels occluding root panel letters, duplicate `clipPath` IDs (`cp1`) colliding across merged panels, or SVG/PDF/PNG visual divergence.
8. **False circularity**: bending a linear clinical or analytical workflow into a closed ring with an oversized empty central hub.

*(Note: context-specific scientific diagrams such as CONSORT flow boxes, legend boxes, or true recurrent cycles are valid when their geometry directly encodes the science—never blindly apply rules without scientific judgment.)*

## Practical revise loop

### Round A — structural (before polish)
- Confirm content graph, exact numbers/denominators, overall reading path, and chosen renderer/visual grammar.
- Test whether at least one substantial element (box, divider, subtitle, icon) can be deleted to improve clarity.
- Verify the scientific authority of every connector, arrow, and statistical bracket.

### Round B — illustration, iconography & Swiss-grid composition
- Inspect every visual asset at real size; enforce one flat 2D orthographic thin-line icon grammar centered by `ink_bbox`.
- Verify 2-hue + neutral ink hierarchy and asymmetric space allocation matching inferential importance.
- Align outer plate edges and panel-letter rails; remove divider lines and card borders.

### Round C — production, editorial & cross-format parity QC
- Inspect final-size text (`>= 5.5–6 pt`), stroke weights, miter joins, panel labels, edge clipping, and vector fidelity on the **rendered 300-DPI PNG**.
- Run `scifig audit fig.svg fig.pdf fig.png --contract ... --stats ... --min-dpi 300 --editorial --check-parity --strict` plus `scifig set audit` and `repro-check`.
- Confirm SVG, PDF, and PNG agree on physical mm dimensions, extractable text recall (`>= 0.90`), and visual pixel parity (`MAE <= 6.0`, `diff_frac <= 0.03`).

### Round D — independent editorial question
Ask:
> If I removed the decorative styling, would this still communicate a meaningful scientific process, result, relation, or contrast more clearly than a short list or table?

If **no**, redesign or convert to a `gt-table-r` publication table. If **yes**, stop once structural, scientific, and QC gates are clean.

## Example critique: a development-to-monitoring process

**Brief:** development -> locking -> validation -> deployment -> monitoring, with change-management feedback.

**Weak outcome:** five equal light-filled rounded boxes (`uniform_rounded_cards`) arranged on a colored ring, five mismatched clip-art icons, em-dash subtitles (`llm_typography_tic`), muted horizontal divider line (`decorative_divider_line`), and a full circle implying every cycle restarts identically.

**Better solution:** keep development-to-monitoring order unmistakable on a linear/open-loop trajectory; show locking as an explicit gate, validation as a check, monitoring as a continuing activity, and a **conditional** feedback arc for detected drift. Use neutral slate ink + 1 primary accent hue (+ 1 secondary highlight only for the drift trigger), flat 2D orthographic icons only where they add meaning, and calibrated whitespace instead of rounded cards.

## Stop criteria and reporting

- **Cannot deliver as final**: wrong science, fabricated statistics/images, missing required sources, `placeholder_text` or `duplicate_svg_ids` errors, severe unreadability, invalid/prohibited submission format, or unresolved essential licensing.
- **Needs editorial revision**: inline panel title banners, decorative divider rules, uniform rounded cards, unstripped tool watermarks, `light-dark()` CSS corruption, mismatched icon styles, busy labels, or semantically false arrows.
- **Advisory**: subjective preference for a minor shade tweak or an explicitly documented alignment exemption (`> 1.5 pt`) without scientific or readability impact.

At final handoff report: what was visually inspected, which defects were repaired, exact `scifig audit --editorial --check-parity` results, any residual limitations, and which files are editable masters vs production deliverables. Never claim "Nature quality" was objectively certified.
