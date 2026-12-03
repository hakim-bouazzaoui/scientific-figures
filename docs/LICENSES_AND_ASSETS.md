# Licenses, external tools, and visual assets

This document is an engineering policy, not legal advice.

## General rule

Do not copy upstream code merely because a repository is public. Record the license and choose one of three integration modes:

1. **clean reimplementation of ideas/conventions**;
2. **external dependency / adapter**;
3. **permitted code reuse with required notices**, only when there is a clear reason to reuse instead of reimplement.

## Current integration matrix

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
| pyGenomeTracks | GPL-3.0 | external CLI adapter; no vendoring |
| pyCirclize | MIT | optional Python dependency |
| ComplexHeatmap | MIT | external R dependency |
| maftools | MIT | external R dependency |
| ComplexUpset | MIT | external R dependency |
| forestplot | GPL-2.0 | external R dependency; no vendoring |
| viz-bio-cell-mol | private project | delegated specialized backend |
| prism-plot | MIT (drives proprietary GraphPad Prism) | methodological reference only; no dependency or vendored code |
| ggprism | GPL-3.0 | clean-room inspiration of biomedical visual conventions only; zero copied code/themes |
| ggpubr | GPL-2.0 | clean-room inspiration of experimental comparison plots only; zero copied code |
| tidyplots | MIT | clean-room inspiration of modular plot composition only; zero copied code |
| statannotations | MIT | clean-room inspiration of bracket stacking only; independent implementation |
| SciPy / statsmodels | BSD-3-Clause | optional lazy Python extra `[stats]`; never silently installed |
| lifelines | MIT | optional lazy Python extra `[survival]`; never silently installed |

The `drawio-vector` adapter writes the open XML `.drawio` source itself and does not vendor third-party Draw.io/diagrams.net code. If a local diagrams.net/Draw.io executable is used to export PDF/SVG/PNG, that executable remains an external user/environment dependency and is never installed silently by this project.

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

For command-line renderers, final provenance should record:

- tool name and version;
- exact command;
- configuration file;
- input file paths/hashes;
- environment or container identifier if applicable;
- produced files/hashes.

This applies particularly to pyGenomeTracks, optional diagrams.net/Draw.io exports, and future CLI integrations.
