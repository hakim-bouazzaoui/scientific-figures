# Licenses, external tools, and visual assets

This document is an engineering policy, not legal advice.

## General rule

Do not copy upstream code merely because a repository is public. Record the license and choose one of three integration modes:

1. **clean reimplementation of ideas/conventions**;
2. **external dependency / subprocess adapter** (zero vendoring, zero silent installs, zero `rpy2`);
3. **permitted code reuse with required notices**, only when there is a clear reason to reuse instead of reimplement.

## Core, optional Python extras & design-reference integration matrix

| Resource | Upstream license/status | Project integration |
|---|---|---|
| figures4papers | CC BY-NC 4.0 | clean reimplementation of visual conventions; attribution; no vendored code/docs |
| scientific-figure-skills | MIT | concepts adapted; no need to duplicate entire suite |
| nature-skills | Apache-2.0 | concepts/selected algorithms may be independently implemented; preserve attribution if code is reused |
| Scientific-Figure-Design | MIT | concepts adapted; no upstream code vendored; internal Draw.io-compatible editable-source generator |
| Rougier book prose | CC BY-NC-SA 4.0 | reference/citation only; independently written docs |
| Rougier example code | permissive BSD-like | reuse possible with notices, but prefer small independent helpers |
| Bioicons website | MIT | site code not needed |
| Bioicons individual icons | mixed per icon | per-asset manifest required |
| Built-in 2D orthographic icons (`scifig.compose.icons`, 12 icons) | MIT | clean-room vector SVGs authored natively in `scifig` with optical `ink_bbox` |
| pyGenomeTracks | GPL-3.0 | external CLI adapter; no vendoring |
| pyCirclize | MIT | optional Python extra `[circos]`; never silently installed |
| SciPy / statsmodels | BSD-3-Clause | optional lazy Python extra `[stats]`; never silently installed |
| lifelines | MIT | optional lazy Python extra `[survival]`; never silently installed |
| Pillow | MIT-CMU | optional lazy Python extra `[qc]` / `[compose]`; never silently installed |
| PyMuPDF (`pymupdf`) | AGPL-3.0-or-later / Artifex Commercial | optional lazy Python extra `[qc]`; zero vendoring; never silently installed |
| cairosvg | LGPL-3.0-or-later | optional lazy Python extra `[compose]` for SVG -> PDF/PNG; zero vendoring; never silently installed |
| resvg-py (wraps Rust `resvg`, MPL-2.0) | MIT (wrapper) / MPL-2.0 (`resvg`) | optional lazy Python extra `[compose]` for SVG -> PNG rasterization; zero vendoring; never silently installed |
| nf-metro | MIT | optional external CLI / Python extra `[metro]` for Mermaid pipeline metro maps; zero vendoring; never silently installed |
| plotnine | MIT | optional Python extra `[plotnine]`; zero vendoring; never silently installed |
| python-pptx | MIT | optional lazy Python extra `[pptx]`; never silently installed |
| Fignimble | BSD-2-Clause | optional external Python composer & macOS editor; zero vendoring; never silently installed |
| ComplexHeatmap | MIT | external Bioconductor R subprocess adapter; zero vendoring |
| maftools | MIT | external Bioconductor R subprocess adapter; zero vendoring |
| ComplexUpset | MIT | external CRAN R subprocess adapter; zero vendoring |
| forestplot | GPL-2.0-only | external CRAN R subprocess adapter; zero vendoring |
| viz-bio-cell-mol | private project | delegated specialized backend |
| prism-plot | MIT (drives proprietary GraphPad Prism) | methodological reference only; no dependency or vendored code |
| ggprism | GPL-3.0 | clean-room inspiration of biomedical visual conventions only; zero copied code/themes |
| ggpubr | GPL-2.0 | clean-room inspiration of experimental comparison plots only; zero copied code |
| tidyplots | MIT | clean-room inspiration + external CRAN R subprocess catalog entry; zero copied code |
| statannotations | MIT | clean-room inspiration of bracket stacking only; independent implementation |

The `drawio-vector` adapter writes the open XML `.drawio` source itself and does not vendor third-party Draw.io/diagrams.net code. Optional local `drawio` / `rsvg-convert` / `Rscript` / `nf-metro` executables remain external user-managed dependencies and are never installed silently (`CR-03`).

---

## Curated R Scientific Visualization Ecosystem (`assets/r_packages_registry.json`)

All **101 verified CRAN (87) and Bioconductor (14) packages** across **9 scientific domains** are executed **strictly across an external `Rscript` subprocess boundary** (`scifig.r.runner`). `scifig` **never imports `rpy2`**, **never copies or vendors** any GPL, LGPL, Artistic, MIT, BSD, or Apache R package code (`CR-01`), and **never runs `install.packages()` or `BiocManager::install()` automatically** (`CR-03`); `scifig r install-plan` emits a read-only script for explicit user review.

`r/scifig_theme.R` is authored clean-room in this repository and interacts with optional R packages exclusively via runtime `requireNamespace()` guards.

| Tier (Count) | Verified Packages — Repository & SPDX License (`assets/r_packages_registry.json`) |
|---|---|
| **`core` (11)** | `ggplot2` (CRAN, MIT), `svglite` (CRAN, GPL-2.0-or-later), `ragg` (CRAN, MIT), `patchwork` (CRAN, MIT), `ggtext` (CRAN, GPL-2.0-only), `marquee` (CRAN, MIT), `systemfonts` (CRAN, MIT), `scales` (CRAN, MIT), `dplyr` (CRAN, MIT), `tidyr` (CRAN, MIT), `jsonlite` (CRAN, MIT) |
| **`layout_and_scales` (17)** | `cowplot` (CRAN, GPL-2.0-only), `aplot` (CRAN, Artistic-2.0), `ggh4x` (CRAN, MIT), `ggnewscale` (CRAN, GPL-3.0-only), `ggrepel` (CRAN, GPL-3.0-only), `ggforce` (CRAN, MIT), `geomtextpath` (CRAN, MIT), `ggblend` (CRAN, MIT), `ggrastr` (CRAN, MIT), `scattermore` (CRAN, GPL-3.0-or-later), `gghighlight` (CRAN, MIT), `ggside` (CRAN, MIT), `scico` (CRAN, MIT), `colorspace` (CRAN, BSD-3-Clause), `viridisLite` (CRAN, MIT), `ggpattern` (CRAN, MIT), `ggfittext` (CRAN, GPL-2.0-only) |
| **`stats_uncertainty` (17)** | `ggdist` (CRAN, GPL-3.0-or-later), `ggridges` (CRAN, GPL-2.0-only), `ggbeeswarm` (CRAN, GPL-3.0-or-later), `tidyplots` (CRAN, MIT), `dabestr` (CRAN, Apache-2.0), `bayesplot` (CRAN, GPL-3.0-or-later), `see` (CRAN, MIT), `marginaleffects` (CRAN, GPL-3.0-or-later), `performance` (CRAN, GPL-3.0-only), `parameters` (CRAN, GPL-3.0-only), `effectsize` (CRAN, MIT), `broom` (CRAN, MIT), `broom.mixed` (CRAN, GPL-3.0-only), `ggExtra` (CRAN, MIT), `GGally` (CRAN, GPL-2.0-or-later), `ggcorrplot` (CRAN, GPL-2.0-only), `corrr` (CRAN, MIT) |
| **`clinical_oncology` (10)** | `consort` (CRAN, MIT), `ggalluvial` (CRAN, GPL-3.0-only), `ggsurvfit` (CRAN, MIT), `survival` (CRAN, LGPL-2.0-or-later), `forestploter` (CRAN, MIT), `forestplot` (CRAN, GPL-2.0-only), `dcurves` (CRAN, MIT), `pROC` (CRAN, GPL-3.0-or-later), `plotROC` (CRAN, MIT), `riskRegression` (CRAN, GPL-2.0-or-later) |
| **`genomics_omics` (19)** | `ComplexHeatmap` (Bioconductor, MIT), `circlize` (CRAN, MIT), `maftools` (Bioconductor, MIT), `plotgardener` (Bioconductor, MIT), `ComplexUpset` (CRAN, MIT), `EnhancedVolcano` (Bioconductor, GPL-3.0-only), `ggmanh` (Bioconductor, MIT), `gggenes` (CRAN, GPL-2.0-only), `ggseqlogo` (CRAN, LGPL-2.0-or-later), `Gviz` (Bioconductor, Artistic-2.0), `karyoploteR` (Bioconductor, Artistic-2.0), `dittoSeq` (Bioconductor, MIT), `SCpubr` (CRAN, GPL-3.0-only), `scater` (Bioconductor, GPL-3.0-only), `clusterProfiler` (Bioconductor, Artistic-2.0), `enrichplot` (Bioconductor, Artistic-2.0), `ggVennDiagram` (CRAN, GPL-3.0-only), `eulerr` (CRAN, MIT), `tidyHeatmap` (CRAN, GPL-3.0-only) |
| **`phylogenetics_bio` (3)** | `ggtree` (Bioconductor, Artistic-2.0), `ggtreeExtra` (Bioconductor, GPL-3.0-or-later), `ggmsa` (Bioconductor, Artistic-2.0) |
| **`math_physics_networks` (13)** | `ggraph` (CRAN, MIT), `tidygraph` (CRAN, MIT), `igraph` (CRAN, GPL-2.0-or-later), `metR` (CRAN, GPL-3.0-only), `latex2exp` (CRAN, MIT), `isoband` (CRAN, MIT), `ggdensity` (CRAN, MIT), `ggpointdensity` (CRAN, GPL-3.0-or-later), `ggtern` (CRAN, GPL-2.0-only), `sf` (CRAN, MIT), `ggspatial` (CRAN, GPL-3.0-only), `rayshader` (CRAN, GPL-3.0-only), `treemapify` (CRAN, GPL-3.0-or-later) |
| **`ml_dl_interpretability` (7)** | `shapviz` (CRAN, GPL-2.0-or-later), `ggdag` (CRAN, MIT), `DALEX` (CRAN, GPL-2.0-or-later), `probably` (CRAN, MIT), `yardstick` (CRAN, MIT), `DiagrammeR` (CRAN, MIT), `DiagrammeRsvg` (CRAN, MIT) |
| **`publication_tables` (4)** | `gt` (CRAN, MIT), `gtsummary` (CRAN, MIT), `gtExtras` (CRAN, MIT), `modelsummary` (CRAN, GPL-3.0-only) |

*License distribution across the 101 external R packages: 52 MIT, 15 GPL-3.0-only, 9 GPL-3.0-or-later, 8 GPL-2.0-only, 7 Artistic-2.0, 6 GPL-2.0-or-later, 2 LGPL-2.0-or-later, 1 BSD-3-Clause, 1 Apache-2.0. Filter by license anytime with `scifig r catalog --license-contains MIT --human`.*

---

## Manimble and BioCartoon

| Resource | Upstream license/status | Project integration |
|---|---|---|
| Manimble engine/editor code | BSD-2-Clause | External optional GUI and package-conversion CLI; no upstream code vendored |
| BioCartoon catalogue and command-line/MCP source | BSD-2-Clause | External optional scientific-asset search and download; no upstream code vendored |
| BioCartoon graphical editor/web app | AGPL-3.0-or-later | External app only; never copy the editor's code into this toolkit |
| BioCartoon catalogue artwork | Mixed: CC0, public domain, CC BY, CC BY-SA, MIT, BSD, etc. | Individual icon license, credit, source, and modification metadata are required; preserve author when supplied and warn when absent |

A BioCartoon `get ID --json` record provides `license`, `credit`, `source`, an author field (possibly empty), and applicable SVG/PNG URLs. Inspect the actual icon; a successful keyword search is not scientific validation. Register a **downloaded** selected icon with `scifig assets biocartoon-register --metadata asset.json --file selected.svg --used-in fig1`. The register operation is offline, hashes the local file, and uses a separate `.scifig/assets/biocartoon.json` manifest; it neither downloads nor modifies the icon. Every adaptation requires a modification note. Some icons are PNG-only.

Refer to `docs/EXTERNAL_RESOURCES_MANIMBLE_BIOCARTOON.md`. The asset license, rather than the application's BSD or AGPL license, determines permissible figure reuse and credit requirements.

## Bioicons asset manifest

Every Bioicons asset used in a deliverable should have at least:

```yaml
asset_id: bioicons:<stable-name>
name: <icon name>
author: <author>
license: <license>
source: <canonical source URL or repository path>
retrieved_at: <date>
sha256: <hash>
modified: false
modification_note: null
used_in:
  - <figure id>
```

If the icon's license requires attribution or a modification statement, generate that text into the submission/presentation asset notes.

Default automated asset searches should prefer permissive assets (for example CC0/MIT/BSD) when scientifically equivalent choices exist, but must not misrepresent the license of a specific icon.

## External commands

For external CLI and R subprocess renderers, final provenance should record:

- tool name and version (plus `scifig r env-snapshot` for R package versions);
- exact command;
- configuration / script file;
- input file paths/hashes;
- environment or container identifier if applicable;
- produced files/hashes.

This applies particularly to external R adapters, `nf-metro`, `pyGenomeTracks`, optional `drawio`/`rsvg-convert` exports, and future CLI integrations.
