# Roadmap

## V1.0 — core contracts, routing, QC, and quantitative renderer

- [x] LLM-agnostic architecture
- [x] clean house-style implementation
- [x] core Matplotlib export helpers
- [x] physical-point panel labels
- [x] basic plot helpers
- [x] renderer registry
- [x] Figure Contract schema
- [x] upstream reference/license documentation
- [x] medium profiles: manuscript / slides / poster / web
- [x] paper-palette schema + normalized canonical hash
- [x] paper-palette freeze/lock + Figure Contract binding + cross-figure drift validator
- [x] Figure Contract CLI (`scifig plan`, `validate`)
- [x] deterministic renderer routing CLI (`scifig route`) with contract write-back
- [x] rendered raster sanity audit
- [x] PDF text/font/replacement-glyph audit
- [x] physical panel-alignment audit with explicit exemptions; internal default tolerance 1.5 pt
- [x] PDF text-collision audit and marked QA overlay
- [x] accessibility/color audit (contrast, Delta-E screen, color-only/alt-text contract checks)
- [x] reproducibility manifest + environment capture + drift audit
- [x] reproducibility packaging with checksums
- [x] runtime registry/schemas/style profiles packaged for normal wheel installs

## V1.1 — biomedical and genomic adapters

- [x] pyCirclize plan/execution adapter (currently chord, Circos, circular-genome)
- [x] pyGenomeTracks config/CLI adapter
- [x] ComplexHeatmap R adapter (heatmap + oncoprint)
- [x] maftools R adapter for common MAF figures with analytical provenance
- [x] ComplexUpset R adapter
- [x] forestplot R adapter
- [x] Bioicons indexed asset provider with per-icon license/source/author/hash manifest
- [x] external `viz-bio-cell-mol` handoff contract preserving DATA/MODEL/ILLUSTRATION
- [x] adapter-backed `scifig render` layer; plan-only by default, explicit `--execute`, never installs dependencies silently

Coverage is deliberately explicit rather than pretending every upstream function is wrapped. New subtypes can be added to the same render-spec/adapter contract without changing the core architecture.

## V1.2 — reusable figure catalog

The catalog is operational and exposes status per template: `ready`, `adapter-ready`, or `scaffold-only` when a future template still lacks a renderer.

- [x] ROC / PR / calibration / confusion matrix
- [x] general distribution template family (box, violin, grouped/ungrouped histogram)
- [x] paired longitudinal change
- [x] longitudinal patient/treatment timeline
- [x] Kaplan–Meier (descriptive KM; no fabricated CI/log-rank p-value)
- [x] simple forest plot + advanced forestplot-R template
- [x] complex heatmap / oncoprint through ComplexHeatmap
- [x] annotated multi-omics ComplexHeatmap preset with sample/feature annotations and explicit split fields
- [x] genomic tracks through pyGenomeTracks
- [x] chromosome / CNV genome profile
- [x] variant/protein-position lollipop
- [x] mutational-signature exposure visualization (visualization only; no signature inference)
- [x] Circos / structural-variant link template
- [x] UpSet template
- [x] MAF oncoplot and MAF lollipop templates
- [x] `scifig template list/show/init` scaffolding workflow
- [x] editable cohort-flow vector adapter with native `.drawio` source + SVG preview
- [x] editable ML / multimodal architecture vector adapter
- [x] editable mechanism/workflow vector adapter with DATA/MODEL/ILLUSTRATION semantics

See `docs/TEMPLATES.md` for required columns, scientific limitations, and execution status.

## V1.3 — paper- and presentation-level orchestration

- [ ] figure-set manifest
- [ ] cross-figure typography consistency audit
- [ ] manuscript vs slides derivative generation from one contract
- [ ] PowerPoint-oriented SVG/transparent PNG export profiles
- [ ] optional PPTX-native composition layer
- [ ] caption + alt-text artifact generation
- [ ] journal profile verification workflow

## Later

- optional, advisory visual-regression baselines when a figure family benefits from them; avoid brittle pixel-perfect CI across renderer/font versions;
- journal-specific verified profiles maintained with access date/source;
- richer image-panel integrity checks;
- reproducible graphical-abstract workflow;
- optional corpus/reference-figure mining with explicit provenance;
- additional domain renderers when they solve a recurring scientific need.
