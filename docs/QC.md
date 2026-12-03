# Rendered QC contract

Automated QC is primarily a diagnostic layer, not a substitute for scientific or final-size visual review. Missing/corrupt outputs and invalid reproducibility metadata are blocking errors; typography, palette, contrast, collisions, and alignment are advisory by default unless strict mode is explicitly requested.

## Raster sanity

`audit_raster()` verifies that a raster exists, is non-empty, has plausible dimensions, is not fully transparent, and has enough luminance variation to avoid silently accepting blank/near-blank renders. Thresholds are deliberately conservative and can be overridden.

## PDF text, fonts, and glyphs

`audit_pdf()` reports page count, extractable text, PDF fonts and embedding state, Unicode replacement glyphs, text extending outside the page, and likely word-level collisions. If a QA path is supplied, collision rectangles are written as annotations to a marked copy of the PDF.

A PDF with no extractable text is flagged because labels may have been converted to paths or rasterized. This is a review warning rather than a universal failure: some external tools or submission systems can legitimately outline text.

## Physical panel alignment

Matplotlib renderers can call `write_geometry_manifest()` after the final layout draw. Both plot-area and tight/decorated panel boxes are recorded in physical points. Comparable-panel groups declare which edges should align. The default gate is:

```text
target maximum edge drift <= 1.5 pt
```

This 1.5 pt value is an internal project default informed by the reviewed multi-panel workflow; it is not presented as a Nature or other journal requirement. Exceeding this target produces a warning by default. Intentional asymmetric panels, insets, or colorbar structures can use an explicit exemption with a reason. Strict mode upgrades non-exempt alignment drift to an error.

## Collision audit

The core PDF collision screen detects overlapping extracted text words and can write a marked QA PDF. This intentionally favors review sensitivity over pretending to solve every layout collision automatically. Image-object, vector-object, and semantic overlaps remain part of final visual inspection.

## Accessibility and color

Color QC includes sRGB contrast against a declared background and CIELAB Delta-E screening between categorical colors. Delta-E is not a color-vision-deficiency simulation. A Figure Contract can also declare whether color is the only encoding and list redundant encodings such as labels, markers, line styles, or hatching. Web contracts are warned when alt text is absent.

## Statistical integrity (`audit_statistics_contract`)

When a Figure Contract is passed to `scifig audit --contract <contract.yaml>` (with optional `--stats <stats.json>`), `audit_statistics_contract()` checks statistical integrity invariants and reports findings under the `contract_statistics` key (alongside `contract_accessibility`), without blocking legacy contracts that declare `"statistics": {}`:

- **Blocking errors**: malformed `statistics` block, missing or schema-invalid `stats_file`, `stats_sha256` hash drift against the referenced `stats.json`, star-only notation (`annotation_style: "stars"`) in `survival` or `oncology` contexts (where explicit p-values are mandatory), and non-finite or out-of-range comparison p-values.
- **Advisory warnings** (blocking under `--strict`): unlabeled error bars (`error_bar_type` absent), `normality_gate_used: true`, multiple pairwise comparisons lacking `multiple_testing_correction` or `p_adjusted`, possible pseudoreplication when `replicate_structure: "biological_and_technical"` pools technical replicates, unmapped comparison groups, and undocumented missingness/denominators.

## Reproducibility

Final figures should have a manifest binding:

- Figure Contract hash;
- frozen paper palette hash when used;
- validated `stats.json` hash when statistical analyses are attached (`--stats`);
- raw/derived input hashes relevant to the figure;
- plotting/analysis code hashes;
- output hashes;
- renderer and renderer version when known;
- invocation command when reproducible from a command;
- Python/platform and key package versions (including optional `scipy`, `statsmodels`, and `lifelines` when installed).

Reproducibility drift in recorded data/code/stats/output hashes must be resolved explicitly, not by silently refreshing hashes. Paper-palette drift is different: palettes are allowed to evolve through a deliberate thaw/edit/re-freeze cycle, producing a new snapshot hash and requiring only the affected figures to be re-bound/regenerated.

