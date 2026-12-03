"""Twelve-panel Fignimble multi-renderer composite for the scifig README showcase.

Combines:
  a. Five-step experimental workflow using CC0 Bioicons SVGs (BioRender replacement)
  b. Four-stage alluvial Sankey flow across cohort, genome, transcriptome, and assay
  c. Whole-genome CNV + somatic SV Circos rendered separately by pyCirclize
  d-f. GWAS Manhattan (rasterized background), QQ plot, and COSMIC SBS96 spectrum
  g-i. Differential RNA-seq Volcano, SVD PCA + 95% ellipses, and pathway enrichment
  j-l. Decoupled stats.json panels: nested CRISPR SuperPlot, 4PL dose-response, KM PFS
"""

from __future__ import annotations

from fignimble import Figure

from style import BRICK, CARD_BG, INK, LIGHT_BORDER, NAVY, SLATE, STEEL, STYLE, TEAL

fig = Figure(width=212, height=266, style=STYLE)

# ---------------------------------------------------------------------------
# Row 1 (a): CC0 Bioicons workflow schematic replacing manual BioRender art
# ---------------------------------------------------------------------------
fig.rect(
    9.0,
    5.5,
    197.0,
    33.5,
    stroke="#E2E8F0",
    fill=CARD_BG,
    width=0.55,
    radius=2.0,
    label="auto",
    label_dx=-3.2,
    label_dy=-0.8,
)

workflow_steps = [
    ("1. Patient Cohort", "Biopsy & ctDNA\n(N = 240 donors)", "assets/icons/blood_sample_tube.svg", NAVY),
    ("2. Multi-Omics", "WGS, GWAS & bulk\nRNA-seq profiling", "assets/icons/sequence_histogram.svg", TEAL),
    ("3. 3D Organoids", "Donor matrix lines\n(N = 4 / genotype)", "assets/icons/embedded_organoid.svg", STEEL),
    ("4. CRISPR Edit", "Isogenic BRCA2-KO\n& RAD51C-KO clones", "assets/icons/CRISPR_Cas9.svg", BRICK),
    ("5. Screen & QC", "4PL sensitivity &\nsurvival follow-up", "assets/icons/96_well_plate_cells.svg", NAVY),
]

card_w = 34.0
card_h = 28.0
gap_x = 5.25
start_x = 12.0
card_y = 8.2

for idx, (step_title, step_desc, icon_path, accent) in enumerate(workflow_steps):
    cx = start_x + idx * (card_w + gap_x)
    fig.rect(
        cx,
        card_y,
        card_w,
        card_h,
        stroke=LIGHT_BORDER,
        fill="#FFFFFF",
        width=0.55,
        radius=1.5,
        label=None,
    )
    fig.rect(
        cx,
        card_y,
        card_w,
        1.4,
        stroke=None,
        fill=accent,
        radius=0.5,
        label=None,
    )
    fig.image(
        icon_path,
        x=cx + 3.5,
        y=card_y + 2.6,
        w=card_w - 7.0,
        h=12.6,
        fit="contain",
        label=None,
    )
    mid_x = cx + 0.5 * card_w
    fig.text(step_title, x=mid_x, y=card_y + 16.5, size=6.4, weight="bold", color=INK, align="center")
    fig.text(step_desc, x=mid_x, y=card_y + 20.1, size=5.8, color="#475569", align="center")
    if idx < len(workflow_steps) - 1:
        ax_x1 = cx + card_w + 0.8
        ax_x2 = cx + card_w + gap_x - 0.8
        fig.arrow(ax_x1, card_y + 13.8, ax_x2, card_y + 13.8, width=0.65, color=SLATE, head=1.3)

# ---------------------------------------------------------------------------
# Row 2 (b-c): Stratified Alluvial Sankey + pyCirclize Genome Circos
# ---------------------------------------------------------------------------
fig.panel("panels/sankey.py", function="draw_sankey", x=9.0, y=43.0, w=127.0, h=57.0)
fig.image("assets/circos_genome.pdf", x=142.0, y=43.0, w=63.0, h=57.0, fit="contain", label="auto")

# ---------------------------------------------------------------------------
# Row 3 (d-f): GWAS Manhattan, QQ plot, and COSMIC SBS96 mutational spectrum
# ---------------------------------------------------------------------------
fig.panel("panels/genomics_pop.py", function="draw_manhattan", x=9.0, y=104.5, w=85.0, h=47.0)
fig.panel("panels/genomics_pop.py", function="draw_qq", x=99.0, y=104.5, w=43.0, h=47.0)
fig.panel("panels/genomics_pop.py", function="draw_sbs96", x=147.0, y=104.5, w=59.0, h=47.0)

# ---------------------------------------------------------------------------
# Row 4 (g-i): Differential RNA-seq Volcano, SVD PCA, and Enrichment Dot Plot
# ---------------------------------------------------------------------------
fig.panel("panels/transcriptomics.py", function="draw_volcano", x=9.0, y=156.0, w=62.0, h=48.0)
fig.panel("panels/transcriptomics.py", function="draw_pca", x=76.0, y=156.0, w=56.0, h=48.0)
fig.panel("panels/transcriptomics.py", function="draw_enrichment", x=137.0, y=156.0, w=69.0, h=48.0)

# ---------------------------------------------------------------------------
# Row 5 (j-l): Decoupled stats.json Experimental Biology + Clinical Survival
# ---------------------------------------------------------------------------
fig.panel("panels/experimental_clinical.py", function="draw_superplot", x=9.0, y=208.5, w=55.0, h=52.5)
fig.panel("panels/experimental_clinical.py", function="draw_dose_response", x=69.0, y=208.5, w=63.0, h=52.5)
fig.panel("panels/experimental_clinical.py", function="draw_survival", x=137.0, y=208.5, w=69.0, h=52.5)
