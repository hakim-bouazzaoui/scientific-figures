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
- [x] Kaplan–Meier (descriptive KM without fabricated p-values, plus full lifelines CI/log-rank/risk-table support via `stats.json`)
- [x] simple forest plot + clinical unified forest plot (OR/RR/HR/MD, log scale, table columns) + advanced forestplot-R template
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

- [x] figure-set manifest
- [x] advisory cross-figure typography/palette consistency audit
- [x] manuscript / slides / poster / web derivative generation from one scientific contract/render spec
- [x] PowerPoint-oriented SVG + transparent PNG derivative specs
- [x] optional PPTX-native composition layer (`python-pptx` extra)
- [x] conservative caption + alt-text artifact generation
- [x] journal profile verification workflow with explicit official sources, access date, and requirements
- [x] medium parameters applied at Matplotlib render time rather than raster-resizing finished figures

See `docs/ORCHESTRATION.md` for commands, guarantees, and limitations.

## V1.4 — biomedical statistics and experimental / clinical / genomic plotting

- [x] renderer-independent `src/scifig/stats/` engine with lazy optional `[stats]` (`scipy`, `statsmodels`) and `[survival]` (`lifelines`) extras
- [x] schema-validated `stats.json` (`schemas/stats-result.schema.json`) with external R/Python import (`lme4`/`glmmTMB`/`DESeq2`/`edgeR`/`limma`)
- [x] autonomous `scifig stats` CLI (`list-methods`, `describe`, `compare`, `categorical`, `correlate`, `regress`, `dose-response`, `survival`, `agreement`, `validate`)
- [x] modular zero-`pyplot`, Fignimble-safe `src/scifig/plots/` package (`core`, `annotations`, `experimental`, `clinical`, `genomics`) with `subdivide_axes()`
- [x] Nature/NEJM p-value annotation policy (`explicit_p` default, mandatory in `survival`/`oncology`, opt-in stars in experimental biology, anti-collision brackets)
- [x] 9 experimental biology primitives (column scatter/beeswarm, summary errorbar, bar+points, box/violin+points, paired, grouped scatter, SuperPlot, estimation plot, XY kinetics, 4PL/3PL dose-response)
- [x] 7 clinical & oncology primitives (Kaplan–Meier + censoring/CI/risk table, unified forest plot, Bland–Altman, waterfall, swimmer, spider, proportions CI)
- [x] 8 genetics & genomics primitives (Volcano & MA with DESeq2/edgeR/limma presets, Manhattan & QQ with >5000-point rasterization, PCA & scree, SBS96 mutational spectrum, enrichment dot plot)
- [x] optional `style.domain_profile: "biomedical"` (`styles/domain/biomedical.yaml`) without locking palette, dimensions, or journal typography
- [x] statistical integrity QC (`audit_statistics_contract` under `contract_statistics`) and manifest `--stats` SHA-256 provenance binding
- [x] expanded reusable catalog (47 templates) and adversarial biostatistical oracle verification

See `references/biomedical-stats.md` and `docs/TEMPLATES.md` for full details.

## Editorial-quality visual guidance

- [x] Source-checked Nature/Nature Reviews/Cell Press editorial guidance, peer-reviewed figure-design methods and community workflow links, curated with source type and date.
- [x] Design-first guidance for conceptual diagrams, review illustrations, cycles, mechanisms, graphical abstracts and selective BioCartoon composition.
- [x] Reusable LLM art-direction prompt with three concrete briefs and a non-brittle real-render critique/repair rubric; linked from AGENTS, SKILL and README.
- [ ] **Optional original exemplar gallery**: produce and visually inspect a small set of original, science-checked SVG/PDF examples (e.g. conditional cycle, cell mechanism, data/illustration multipanel). Include editable source, figure brief, critiques, provenance and explicit rights. Do not bulk copy published Nature/Cell artwork.
- [ ] **Evidence of improvement**: compare actual baseline vs new-guidance results on representative scientific briefs, preferably with blinded expert feedback; optimize instructions only when weaknesses recur. Do not invent a universal aesthetic score.
- [ ] **Optional visual review helper**: assemble final-size preview/contact sheets and a structured manual critique record without blocking CI on arbitrary font/color/pixel exactness.

## Later

- optional, advisory visual-regression baselines when a figure family benefits from them; avoid brittle pixel-perfect CI across renderer/font versions;
- richer image-panel integrity checks;
- reproducible graphical-abstract workflow;
- optional corpus/reference-figure mining with explicit provenance;
- additional domain renderers when they solve a recurring scientific need;
- release/versioning automation after the bootstrap branch is merged and stabilized in real projects.
