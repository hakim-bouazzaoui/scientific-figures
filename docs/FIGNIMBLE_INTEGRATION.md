# Fignimble workflow

Fignimble is the preferred **composer** for manuscript multipanel and heterogeneous figures, not a replacement for scientific panel renderers. Keep the Figure Contract, source data, analysis scripts, semantic palette, assets and manifest canonical. The native Python figure is the editable composition. Keep simple/specialized standalone routes unchanged.

Upstream: https://github.com/pachterlab/Fignimble and https://pachterlab.github.io/Fignimble/. Optional Python engine (API target 0.3.2), macOS editor optional; Linux headless. Install explicitly into the same environment as scifig, e.g. use the inspected source revision below; not yet integration-tested. Do not silently install or follow moving main for a final build.

```bash
python -m pip install 'git+https://github.com/pachterlab/Fignimble.git@b0c1bb821119d2400d608eab0392104a280c0eb9'
``` Record the actual version/commit, dependency lock, fonts and OS. Do not redistribute PyMuPDF without checking its licensing terms.

## Native projects

Keep fig1.py, style.py, panels/*.py, images/, requirements/lock and data references together. A panel function receives a Matplotlib Figure (`def draw(fig): ax = fig.add_subplot()`); do not create a second figure. Every primitive in `scifig.plots.{experimental,clinical,genomics,annotations}` is strictly zero-`pyplot` and accepts either an `Axes` or a `FigureBase` (using `scifig.plots.subdivide_axes()` for multi-part layouts such as Kaplan–Meier curves with aligned risk tables or Dabest-style estimation plots), so biomedical, clinical, and genomic panels compose directly inside Fignimble panels while consuming validated `stats.json` outputs. Optional `style.domain_profile: "biomedical"` propagates cleanly through the Fignimble adapter without overriding verified journal typography. Extract existing template drawing logic rather than duplicating statistics. Use the specialized R/pyCirclize/Draw.io/Blender outputs as PDF/SVG or appropriate raster images; regenerate them at target physical size when needed. Preserve source vector text, resolution, aspect ratio, and asset credits. BioCartoon assets still need individual license and provenance checks.

Use literal mm coordinates for GUI edits, points for fonts/lines. Use native `Panel`, `Image`, `Design`, `Grid`, `Row`, `Column`, insets and annotations. Preserve scientific identity separately from rendered letters; map OIDs to stable panel IDs in render options. Keep labels explicit when manuscript references are fixed; do not add duplicate embedded letters. Shared legends only when semantics match. No blanket grid or fixed palette. Preserve user edits, existing layouts and original files. A new source derivative can change layout explicitly if necessary; do not treat scaling imported art as re-rendering.

## Headless and editorial checks

```bash
scifig route multipanel
scifig journal list
scifig journal resolve "npj Genomic Medicine" --out .scifig/journals/npj-genomic-medicine.json
scifig render examples/fignimble/render.yaml --out-dir results/fig1-qc
scifig render examples/fignimble/render.yaml --out-dir results/fig1-qc --execute
```

Run from the project working directory, paths in specs are relative to that directory. Native CLI: `fignimble snapshot fig1.py --dpi 300`, `fignimble info fig1.py --json`, `fignimble check fig1.py`, `fignimble export fig1.py fig1.pdf`. Our adapter uses the Python engine in a subprocess, generates an execution plan, and requires explicit execution of trusted source code. An upstream export exit code alone is not proof of success; panel errors block publication of the staged output. Warnings remain advisory unless strict_preflight is requested. Geometry reports upstream native plot margins or alignment targets in physical points where available (verify final rendered positions separately); external and rotated plot areas are not invented. Review plots and final-size export, and run the existing scifig audit/manifest/repro-check and cross-figure checks.

## Journal extensions

`src/scifig/resources/fignimble_journals.json` is a mapping keyed exactly like upstream JOURNALS, with name, publisher, widths, font, font_size, min_font, dpi (photo/combination/line), labels, checked, source and optional note. Add a new entry using this same structure; never patch installed upstream files or create competing schemas. Upstream wins on matching keys. Local extensions are registered in the adapter process only. With Fignimble absent, list/resolve can still use local npj entries; install Fignimble explicitly to access its other presets.

npj Genomic Medicine, Precision Oncology (alias npj Oncology), Breast Cancer, Digital Medicine, Systems Biology and Applications, Biomedical Innovations and Structural Biology are initial extensions. Provisional 88/180 mm, 8 pt, min 5 pt, 600/1200 combination/line DPI are working defaults, NOT title-specific verified requirements. The publisher guidance for content types specifies lowercase a), b), c) and one-page composites. Precision Oncology/Digital Medicine submission guidance additionally specifies readable sans-serif lettering, 1 pt thinnest lines, RGB and >=300 dpi; note the lowercase bold guidance and punctuation convention in different sections. See title-specific official sources:
- https://www.nature.com/npjgenmed/content-types
- https://www.nature.com/npjprecisiononcology/for-authors-and-referees/submission-guidelines
- https://www.nature.com/npjbcancer/content-types
- https://www.nature.com/npjdigitalmed/for-authors-and-referees/submission-guidelines
- https://www.nature.com/npjsba/content-types
- https://www.nature.com/npjbiomedinnov/for-authors-and-referees/submission-guidelines
- https://www.nature.com/npjstructbiol/content-types

The separate npj_documented_guidance.json resource records only individually sourced facts, outside the upstream-shaped preset registry. Resolve returns those facts and sources alongside the provisional preset; it does not mark the full journal profile verified. Review official instructions again for the article type, revision stage and submission date. Search official sources for unknown journals; do not guess or auto-verify. Use existing `scifig journal init/verify` with dated sources and explicit requirements; distinguish obligations/recommendations/unknown fields. Preset widths and font sizes do not imply actual publication rules. An estimated preset is useful for layout, not a compliance certificate.

## Non-destructive journal derivative

Duplicate only the editable figure source and style for a persistent editorial variant, keeping panel code/data unchanged. For a quick render override use options.journal plus optional options.journal_profile, and options.style_overrides (Style fields and a labels mapping). Verified profile typography fields font, font_size, min_font, linewidth, labels override the preset; other requirements need explicit review. Style is applied in memory, preserving semantic palette and geometry by default. The source is not changed. Journal overrides remove conflicting inherited rc typography defaults; explicit settings inside panels and imported files still require inspection. For persistent editable GUI variants, explicitly author the same settings into a new style.py and new native figure, and register local presets through `scifig.fignimble_journals.register_extensions()` if scifig is available in the editor environment. Unknown journal: use an explicit verified style override rather than falsely assigning another journal.

Compare original physical dimensions to the target. Set output.width_in/height_in as explicit expectations; mismatch stops rendering. If adjustment is required, edit the derivative's native literal geometry or Design weights, preserve panel roles/proportions and rerender; never blindly stretch. Update output path, caption labels and manuscript references deliberately. Bulk adaptation: use the new plan-only command below; existing non-Fignimble figures are listed for manual review rather than silently converted. The derivative contract/spec pairs refer to the original native source, so data and layout are preserved. Review each resulting spec, author any necessary native layout derivative, then run each render with --execute and audit the derivative set. For simple native literal layouts, the explicit resize command below generates a new sibling Python source without executing it. A general automatic rewrite of arbitrary Python layouts and automatic web verification are not implemented; the agent handles these tasks with review.

```bash
scifig set adapt .scifig/figure-set.json --journal 'npj Genomic Medicine' --out-dir derivatives/npj-genmed
# Optional: --journal-profile .scifig/journals/npj-genomic-medicine.json
scifig render derivatives/npj-genmed/fig1/render.yaml --contract derivatives/npj-genmed/fig1/contract.yaml --out-dir derivatives/npj-genmed/fig1/qc --execute
scifig set audit derivatives/npj-genmed/figure-set.json
```

When target dimensions genuinely require it, use a new sibling source (relative panel/data paths stay valid):

```bash
scifig journal resize fig1.py --width-mm 180 --max-height-mm 220 --out fig1_npj.py
```

This is an opt-in proportional layout change, not a blanket requirement: it changes physical literal coordinates, not fonts/lines in points, scale bar lengths, data or statistical definitions. It refuses unsupported dynamic/complex calls rather than guess; advanced layouts and nested spacing can require manual editing. Update the derivative spec to refer to the new source and matching dimensions. Never replace the original. The target numbers above are illustrative, not verified npj requirements.

The existing set entry may contain render_spec; otherwise the planner looks for render.yaml beside contract.yaml. Paths are resolved relative to --root (default current directory). It refuses a nonempty derivative output directory.

## Reproducibility and safety

Keep original contracts, scripts, data hashes, palette snapshots, output and info/geometry artifacts. Use existing scifig manifests/repro-check. Fignimble's interactive cache uses file modification metadata; adapter uses an isolated renderer cache, but upstream @cached functions may still read project-local pickle caches. Before release, review/delete or isolate that cache explicitly; never load untrusted project code or caches. SSH editor mirrors some small files, so do not open hospital patient data remotely without authorization and approved export staging. No silent installs, no new CI workflow, no automatic approval of warnings, and no statistical changes as part of restyling.

Extended engine and visual acceptance testing is tracked temporarily in the roadmap. The implementation is not a certification of journal compliance; check actual outputs before submission.
