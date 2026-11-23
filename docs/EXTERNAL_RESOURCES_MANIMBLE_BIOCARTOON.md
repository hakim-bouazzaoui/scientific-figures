# Manimble and BioCartoon: external scientific-figure resources

Reviewed against the upstream repositories on 2026-11-17. These integrations are **optional**. They complement, rather than replace, the scientific-figures Figure Contract, provenance and quality-control workflow. For fast headless macOS Apple Silicon setup (`pycairo`/`xcb.h`, `pilcompat`), visual contact-sheet curation, headless `Scene.render` + editable `.pptx`/`.pdf` export, parallel multi-agent slide sharding (2 to 3 slides max per subagent), and hard anti-LLM/anti-slop slide gates, read [`MANIMBLE_HEADLESS_AND_SWARM_PLAYBOOK.md`](MANIMBLE_HEADLESS_AND_SWARM_PLAYBOOK.md).

## Roles and routing

| Resource | Use it for | Do not treat it as |
|---|---|---|
| [Manimble](https://pachterlab.github.io/Manimble/) ([source](https://github.com/pachterlab/Manimble)) | Editable Python/Manim Slides decks, animated teaching/presentation sequences, interactive graphical adjustments, conversion of packaged presentations | A general publication-statistics renderer, a cross-platform GUI, or a fully editable PPTX exporter |
| [BioCartoon](https://biocartoon.com/) ([catalog/CLI source](https://github.com/josephrich98/biocartoon); [app source](https://github.com/josephrich98/biocartoon-app)) | Search, inspect and download scientific icon assets; create editable biological illustrations and slide compositions | A replacement for data plots, molecular structure evidence, or a library in which every asset shares one license |

**Recommendation:** keep Matplotlib/R/genome renderers for quantitative evidence; keep Draw.io vector for deterministic editable topology; use Blender/viz-bio-cell-mol for actual 3D cellular/molecular mechanisms. Use Manimble for motion that explains a temporal or mechanistic sequence, and BioCartoon for semantically appropriate, individually licensed SVG/PNG assets. Neither should become the default for every figure.

## Preferred illustration workflow: search first, then compose or generate only what is needed

BioCartoon should be the **first-choice source of pre-existing biomedical illustrations and icons** whenever a figure or presentation needs an illustrated biological object. Its extensive, generally high-quality scientific catalogue makes it a practical free alternative to proprietary illustration libraries such as BioRender. This is a preference for **reusing appropriate assets**, not a claim that every entry is better, that the library covers every mechanism, or that every image is free of attribution requirements.

1. **Identify the required scientific entities**, spatial relationships and actions from the Figure Contract. Separate data-bearing plots from illustrative assets.
2. **Search BioCartoon first for illustrated entities** (e.g. cell types, organelles, chromosomes, proteins, tissues, experimental equipment). Inspect actual previews and relevant variations; do not select based on text-only search rank.
3. **Assess each candidate** for biological correctness, drawing quality, relevance, composition, editability (SVG preferred where genuinely vector; PNG acceptable), license and attribution.
4. **Build a hybrid figure if useful**: combine one or more BioCartoon assets with custom Draw.io/SVG elements, data-driven Matplotlib/R panels, explanatory arrows/labels or original illustration. A generative image technique can supply only missing or genuinely bespoke elements; match the overall aesthetic and do not use generative art to invent data or unsupported molecular/clinical claims.
5. **Check the final whole**, rather than the asset alone: layout, stroke weights, palette, collisions, readability at final size, scientific interpretation, licenses, credits, modification notes and source hashes. Record which elements were reused, adapted or created.
6. **For a presentation or animation**, import the verified assets into Manimble and compose them with Manim shapes, plots and timed transitions. Preserve the editable Python deck and the original asset files. The existing Manimble BioCartoon picker makes this especially convenient.

If no suitable artwork exists or the subject requires exact molecular structures, patient-specific evidence, quantitative visualization or a unique scientific mechanism, use the best specialized renderer or create original artwork. The goal is to avoid **unnecessary regeneration**, not to make every figure look like a collage of icons. This policy is advisory, does not make installation mandatory, and cannot override license or scientific-validity constraints.

## What Manimble actually does

- Manimble's native front end is a **macOS 13+** application (Apple Silicon and Intel); Windows/Linux native front ends are not presently provided.
- The engine is Python and talks JSON-lines over stdio with the Swift/AppKit/Metal editor. A deck is Python **Manim Slides** classes inheriting from `Slide`, with optional `order.txt` and `next_slide()` build boundaries.
- The engine runs real scene code, records objects and layout calls, and patches the Python AST on on-canvas edits. Slide previews are cached; animations require a proper Manim render.
- The editor uses a **working copy**. AI agents can edit that copy; the user must explicitly **Save to Original** to persist changes. No upstream deck is automatically edited by this integration.
- Its BioCartoon picker is already integrated: search/filter, license/credit inspection, insert/click or drag. For compatible SVGs, Manimble can prepare an `SVGMobject` but rejects vectors with unsupported features or large render differences and uses PNG instead. Inspect final icons visually.
- The editor can import PowerPoint/Keynote/Beamer and export PowerPoint/Keynote/Beamer/PDF/MP4. PowerPoint export keeps **ordinary text boxes** editable when requested; formulas, shapes, plots, etc. are pictures, and animations are not preserved as native PowerPoint animations. Export animation as MP4 if needed.
- A portable `.manimble` package captures code, assets and built media after rendering. `manimbler` is a **different tool from the GUI**: it can check/info/extract a package and convert packages to **MP4, PDF or HTML**, not PPTX/Keynote. MP4 needs ffmpeg; PDF/HTML use Manim Slides. MP4 output does not contain audio unless handled separately in the editor/export workflow.

### Optional Manimble adapter in this repository

A Manimble render specification supports **two mutually exclusive input modes**:

1. `inputs.deck`: generate a non-executable handoff file for opening/editing the Python deck on a Mac. Use this for a scientific slide authoring project.
2. `inputs.package`: plan a **real** `manimbler --convert` command for a packaged `.manimble` and an output ending in `.mp4`, `.pdf` or `.html`. Execution remains opt-in.

Example authoring handoff:

```yaml
schema_version: 1
renderer_id: manimble
figure_type: animated-scientific-presentation
inputs:
  deck: presentations/my_talk
output:
  path: derivatives/my_talk.pptx
options:
  scientific_goal: Explain clonal evolution while preserving source data
```

```bash
scifig route animated-scientific-presentation
scifig render presentations/manimble.yaml --out-dir .scifig/render-plans/manimble
# Open the source deck in Manimble on macOS, review each build, Save to Original, export.
```

Example package-conversion plan:

```yaml
schema_version: 1
renderer_id: manimble
figure_type: animated-scientific-presentation
inputs:
  package: packages/my_talk.manimble
output:
  path: derivatives/my_talk.mp4
options:
  fps: 30
  hold: 2
```

```bash
manimbler --check packages/my_talk.manimble
scifig render presentations/manimble-package.yaml # creates an inspectable plan
scifig render presentations/manimble-package.yaml --execute # only when installed and wanted
```

Do **not** claim that `scifig render` authors a new Manimble deck or starts the macOS editor. Do **not** automatically install the editor, `manimbler`, Manim, LaTeX or ffmpeg.

## How BioCartoon works

The **catalogue and CLI** are in `josephrich98/biocartoon` (Rust catalog/CLI with SQLite search and a JSON-RPC MCP server); the **desktop/web editors** live in `josephrich98/biocartoon-app` (separate code and license). The catalogue aggregates thousands of icons from **eight sources**, with a changing total (16,496 in the upstream README reviewed 2026-11-17): BioCartoon, Bioicons, Health Icons, NIAID NIH BioArt, OpenMoji, Reactome, SciDraw and Servier Medical Art.

Relevant metadata includes stable `id`, `source`, `source_name`, `title`, `description`, `category`, `tags`, `variant`, `author`, `license`, `credit`, `source_url`, `svg_url` and PNG `url`. IDs are source-prefixed, e.g. `BA...`, `BI...`, `HI...`, `RE...`, `SD...`, `SV...`, `OM...`, `UG...` or `BC...`. Some collections provide **PNG only** (e.g. Servier); never assume that a catalogued asset has an SVG.

Search returns the *closest* results, which may still be incorrect. Before using an asset, inspect the **actual icon**, verify the scientific semantics, choose the desired colour variant, read `credit` and `license`, then download.

### Optional catalogue CLI

```bash
# Install separately if you choose to (not installed by scientific-figures):
pipx install biocartoon
biocartoon sync
biocartoon --sources
biocartoon --categories

# Prefer scientifically relevant matches, and check each license:
biocartoon search "mitochondria" --icons --limit 12 --json
biocartoon search "cell" --icons --source BA --file-type svg --json
biocartoon search "neuron" --icons --license CC0-1.0 --license PD --json

# Select an actual ID from a reviewed result, then fetch metadata and artwork:
biocartoon get BA001505 --json > asset-BA001505.json
biocartoon fetch BA001505 --out assets/BA001505.svg
# If no SVG is available, select PNG explicitly and use assets/BA001505.png instead.

# Register each *selected* local asset with its original catalogue metadata:
scifig assets biocartoon-register \
  --metadata asset-BA001505.json \
  --file assets/BA001505.svg \
  --used-in fig2

scifig assets biocartoon-search neuron
scifig assets audit --manifest .scifig/assets/biocartoon.json
```

The sample ID/path is an *example*; verify that the selected ID has an SVG before running the SVG fetch. The register command never downloads artwork or contacts the catalogue. It requires the saved `biocartoon get ID --json` metadata and the downloaded local file, records their provenance, and hashes the actual selected file. The manifest is separate from Bioicons' existing local manifest so an upstream Bioicons item discovered via BioCartoon retains both its original collection and its catalogue identity.

The standalone MCP server runs with `biocartoon mcp`. It exposes `search_assets`, `get_asset`, `asset_variants`, `asset_image`, `browse_assets`, `list_sources`, `list_categories`, `sql_query`, `db_schema`, `list_templates` and `template_image`. Templates are **whole BioCartoon slide compositions**, not ordinary icons; the standalone CLI's normal search may not include them, while the editor's bundled CLI can. Connect the MCP server only in an environment where the user has chosen to install and trust it; do not require it for `scifig` core.

The **editor build** of BioCartoon's MCP server extends the standalone catalog tools with live canvas operations. Its source documents `canvas_state`, `canvas_insert_asset`, `canvas_render`, `canvas_move_items` and `canvas_update_item`: a coding agent can search the catalog, inspect a candidate image, insert it, move/edit it, and inspect a rendered slide. These commands require a **running BioCartoon editor** on the same computer and are not provided by the standalone catalogue-only CLI. Canvas coordinates use document pixels at **96 dpi**, origin at the **upper-left**, with x/y representing the element's upper-left corner. Treat the editable `.biocartoon` document as the source and preserve asset credits.

BioCartoon's desktop/web editor provides composition, SVG/vector where possible, PNG/PDF/PPTX export, and editable `.biocartoon` projects. Preserve that editable project when it is the asset/figure source; the website and graphical editor are not part of the `scifig` Python dependencies.

## CLI-first, agent-neutral orchestration (ChatGPT, Codex, Hermes, others)

**The upstream BioCartoon executable is the shared interface**. Our toolkit should not duplicate its search engine or ship the catalog. Install it once *in the execution environment of each agent*; the same commands work from any terminal-capable agent:

```bash
uv tool install "biocartoon>=0.4.3"  # or pipx install biocartoon; explicit one-time setup
biocartoon --version --json
biocartoon sync                       # optional refresh of cached catalog
biocartoon search "mitochondrion" --icons --no-sql --limit 12 --json
biocartoon search "T cell" --icons --no-sql --file-type svg --json
biocartoon get ID_FROM_RESULTS --json
# After visually inspecting a candidate and checking its license:
scifig assets biocartoon-acquire ID_FROM_RESULTS --used-in fig3
scifig assets audit --manifest .scifig/assets/biocartoon.json
```

`biocartoon search --json` returns an object with an `icons` array. `biocartoon get ID --json` returns one icon's complete metadata; `biocartoon fetch ID --svg|--png --out FILE --json` downloads it. Our **optional** `biocartoon-acquire` command combines `get`, format-aware `fetch`, saved original JSON and manifest registration for *one selected catalog ID*. The default chooses SVG when published and PNG otherwise; `--format png` is an explicit raster fallback. Reusing the same catalog ID in another figure re-registers the existing local file, merges its `used_in` references and makes **no new CLI/network call**; `--force` is required to refresh, repair or replace an existing download. `--out-dir`, `--manifest`, `--exe`, `SCIFIG_BIOCARTOON_BIN` and `MANIMBLE_BIOCARTOON` allow external execution setups. No download happens merely by importing `scifig`, and no catalog is bulk-downloaded. `scifig assets biocartoon-search` searches **the local provenance manifest only**, not the upstream catalog; use `biocartoon search` for discovery.

`biocartoon mcp` exposes the same catalog to MCP-compatible clients by stdin/stdout. The upstream README documents `claude mcp add biocartoon -- biocartoon mcp`; Codex, Hermes or another host can register the same executable as an MCP **stdio server if that host supports it**. Because the plain CLI is sufficient, MCP is optional, not a required layer. A ChatGPT conversation without an execution environment or a connected tool cannot invoke a user's local binary merely by describing it.

The **BioCartoon desktop-editor build** extends the catalog executable with `biocartoon app <cmd> [JSON]` for a running local editor, and adds templates to search. Examples from upstream: `biocartoon app state`, `biocartoon app insert_asset '{"asset":"BA001506","x":200,"width":300}'`, `biocartoon app render '{"path":"slide.png"}'`. The editor's `app` commands and live-canvas MCP tools **are not available** in the standalone pipx/PyPI catalog-only executable. Keep `.biocartoon` projects editable when that route is used; canvas units are editor pixels, not Manim world coordinates.

### How Manimble and BioCartoon share the same CLI

Manimble's Swift implementation **calls the BioCartoon executable directly** for `search --icons --no-sql --json`, `get`-equivalent metadata, `fetch ... --png/--svg`, taxonomy/facets and offline caching. At the reviewed revision, the integrated picker requires **BioCartoon CLI ≥0.4.3**, and looks at `MANIMBLE_BIOCARTOON`, its own Python environment, an installed BioCartoon desktop app and ordinary PATH locations. The Manimble Python requirements currently pin `biocartoon==0.4.3` for its own environment; do not silently override its dependency choices.

The picker downloads PNG previews and, when an SVG exists, asks the Manimble engine's `svg_icon` operation to prepare/test a usable Manim vector against the PNG. It **falls back to PNG if the visual match fails**, rather than pretending any SVG is automatically editably importable. For icons it imports, Manimble embeds catalog metadata/credit into PNG metadata or a Base64-encoded `biocartoon64:` SVG comment. Preserve that source metadata as well as our independent `scifig` manifest, especially when adapting the asset.

Manimble is also **agent neutral at the source level**. The macOS editor opens a deck working copy at `$MANIMBLE_DECK`, and agents edit Python `Slide` classes and `order.txt` while Manimble watches and renders. `$MANIMBLE_ORIGINAL_DECK` is **not** the directory to edit while the app is open. Its built-in terminal offers Codex/Claude/Gemini and arbitrary custom commands; an agent such as Hermes may use the latter when locally executable. The source deck is saved to its original location by the user in Manimble. Outside the GUI, a terminal agent may write an ordinary Manim Slides Python deck, but `manimbler` **does not author it**: it only inspects/extracts/converts already-built `.manimble` packages. The Python JSON-lines engine (`python -m manimble.rpc`) is a separate advanced front-end protocol, not a substitute for a stable general-purpose `manimbler create` CLI.

Suggested routing: ordinary biological figures → BioCartoon CLI + vector composition + `scifig` QC; editable BioCartoon canvas compositions → desktop editor's `app` CLI/MCP; animated slides → BioCartoon assets + Manimble Python slide deck, macOS editor where available, `manimbler` package conversion when required. Avoid installing the graphical application solely to search for icons.

## Licensing and credit: per asset, not per catalogue

- Manimble's **code** is BSD-2-Clause. The BioCartoon **catalogue/CLI** is BSD-2-Clause; its **graphical app** is AGPL-3.0-or-later.
- The **artwork** has *its own* upstream license: examples include public domain, CC0, CC BY 3.0/4.0, CC BY-SA 3.0/4.0, MIT and BSD. Bioicons and SciDraw contain mixed per-item licensing. **Do not assume BSD-2-Clause applies to icons.**
- For CC BY, preserve the specific credited author, source and license. For CC BY-SA, review share-alike obligations for adapted artwork before use in a publication or derivative.
- Store `biocartoon:<catalog-id>`, original source collection, title, author, `license`, `credit`, canonical source/asset URL, selected local file, SHA-256, retrieval date, modifications and figure usage. Any modification needs an explicit note.
- An absent `author` field from the upstream catalog must not be fabricated: retain the credit/source and flag a review warning, while still requiring a stated individual license and credit. License and readability audits are conservative: scientific relevance and legal suitability require review. No automatic bulk download or commit of the complete catalogue (>1 GB).
- Avoid copying/editing BioCartoon's AGPL application code into this toolkit. Use the separately licensed external CLI, tools and exported files.

## Scientific quality and presentation checks

Preserve the core Figure Contract and source data. Use motion only when it improves comprehension of temporal dynamics, model inference, biological mechanisms or sequential reasoning. Prefer static PDF/SVG for journal evidence. Use readable text and concise transitions for talks. A PNG export from a vector source is a **fallback**, not proof that vector/editable structure survived.

For every final slide or animated figure:

1. Check biological accuracy; distinguish DATA, MODEL and ILLUSTRATION if relevant.
2. Audit icon meaning, file format, attribution and modification notes.
3. Confirm rendering/fonts/cropping and animation order by viewing all builds, not just the last frame.
4. Verify the slide-size export, PowerPoint text/editability limitations and MP4/PDF fallbacks.
5. Preserve the deck/source project, final outputs, commands and hashes in the figure/presentation manifest.

### Verified upstream sources

- https://github.com/pachterlab/Manimble/blob/main/README.md
- https://github.com/pachterlab/Manimble/blob/main/docs/developers/architecture.md
- https://github.com/pachterlab/Manimble/blob/main/docs/sharing/export.md
- https://github.com/pachterlab/Manimble/blob/main/docs/sharing/projects.md
- https://github.com/pachterlab/Manimble/blob/main/docs/guide/pictures.md
- https://github.com/pachterlab/Manimble/blob/main/engine/manimble/svg_icon.py
- https://github.com/josephrich98/biocartoon/blob/main/README.md
- https://github.com/josephrich98/biocartoon/blob/main/NOTICE.md
- https://github.com/josephrich98/biocartoon/blob/main/catalog/src/mcp.rs
- https://github.com/josephrich98/biocartoon/blob/main/catalog/src/query.rs
- https://github.com/josephrich98/biocartoon-app/blob/main/README.md
- https://github.com/josephrich98/biocartoon-app/blob/main/app/src/export.rs
- https://github.com/josephrich98/biocartoon-app/blob/main/app/src/mcp.rs
