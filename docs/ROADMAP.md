# Roadmap

## V1.0 — core contracts and quantitative renderer

- [x] LLM-agnostic architecture
- [x] clean house-style implementation
- [x] core Matplotlib export helpers
- [x] physical-point panel labels
- [x] basic plot helpers
- [x] renderer registry
- [x] Figure Contract schema
- [x] upstream reference/license documentation
- [x] medium profiles: manuscript / slides / poster / web
- [x] paper-palette schema + stable canonical hash
- [ ] paper-palette cross-figure validator and freeze CLI
- [ ] command-line interface (`scifig plan`, `render`, `audit`, `package`)
- [ ] rendered raster sanity audit
- [ ] PDF text/font audit
- [ ] physical panel-alignment audit with explicit exemptions
- [ ] collision audit and marked QA overlay
- [ ] accessibility/color audit
- [ ] reproducibility manifest + environment capture
- [ ] visual regression fixtures and tests

## V1.1 — biomedical and genomic adapters

- [ ] pyCirclize adapter
- [ ] pyGenomeTracks config/CLI adapter
- [ ] ComplexHeatmap R adapter
- [ ] maftools R adapter
- [ ] ComplexUpset R adapter
- [ ] forestplot R adapter
- [ ] Bioicons indexed asset provider with per-icon license manifest
- [ ] external `viz-bio-cell-mol` handoff contract

## V1.2 — reusable figure catalog

Priority templates:

- [ ] ROC / PR / calibration / confusion matrix
- [ ] distribution + paired change
- [ ] longitudinal patient/treatment timeline
- [ ] Kaplan–Meier
- [ ] simple and advanced forest plots
- [ ] complex heatmap / oncoprint
- [ ] genomic tracks
- [ ] chromosome / CNV genome profile
- [ ] variant/protein-domain lollipop
- [ ] mutation signatures
- [ ] Circos / structural variants
- [ ] UpSet
- [ ] cohort flowchart
- [ ] ML architecture and multimodal model schematic
- [ ] mechanism/workflow schematic

## V1.3 — paper- and presentation-level orchestration

- [ ] figure-set manifest
- [ ] cross-figure semantic-color drift audit
- [ ] figure-set typography consistency audit
- [ ] manuscript vs slides derivative generation from one contract
- [ ] PowerPoint-oriented SVG/transparent PNG export profiles
- [ ] optional PPTX-native composition layer
- [ ] caption + alt-text artifact generation
- [ ] journal profile verification workflow

## Later

- journal-specific verified profiles maintained with access date/source;
- richer image-panel integrity checks;
- reproducible graphical-abstract workflow;
- optional corpus/reference-figure mining with explicit provenance;
- additional domain renderers when they solve a recurring scientific need.
