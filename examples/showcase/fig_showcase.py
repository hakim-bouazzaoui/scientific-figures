"""Twelve-panel Fignimble multi-renderer composite for the scifig README showcase.

Combines:
  a. Two-phase experimental schematic with palette-harmonized CC0 Bioicons SVGs
  b. Four-stage alluvial Sankey flow across cohort, genome, transcriptome, and assay
  c. Whole-genome CNV + somatic SV Circos rendered separately by pyCirclize
  d-f. GWAS Manhattan (rasterized background), QQ plot, and COSMIC SBS3 spectrum
  g-i. Differential RNA-seq Volcano, N=240 cohort PCA, and pathway enrichment
  j-l. Decoupled stats.json panels: nested CRISPR SuperPlot, 4PL dose-response, KM PFS
"""

from __future__ import annotations

from fignimble import Figure

from style import BRICK, CARD_BG, INK, NAVY, SLATE, STYLE, TEAL

fig = Figure(width=212, height=264, style=STYLE)

# ---------------------------------------------------------------------------
# Row 1 (a): Two-phase editorial workflow with palette-harmonized CC0 Bioicons
# ---------------------------------------------------------------------------
# Phase I & Phase II editorial group headers and subtle vertical boundary
fig.text("CLINICAL MULTI-OMIC COHORT (N = 240; b-i)", x=47.25, y=4.6, size=5.8, weight="bold", color=NAVY, align="center")
fig.line(10.0, 7.6, 84.5, 7.6, width=0.55, color="#94A3B8")

fig.text("ISOGENIC ORGANOID & TRIAL VALIDATION (j-l)", x=148.75, y=4.6, size=5.8, weight="bold", color=BRICK, align="center")
fig.line(91.5, 7.6, 206.0, 7.6, width=0.55, color="#94A3B8")

fig.line(88.0, 4.4, 88.0, 31.8, width=0.5, color="#CBD5E1", dash="dotted")

workflow_steps = [
    (10.0, 34.5, "1. Donor Biopsy", "Blood & tumor\n(N = 240 donors)", "assets/icons/blood_sample_tube.svg"),
    (50.0, 34.5, "2. Multi-Omics", "WGS, GWAS, SBS96\n& bulk RNA-seq", "assets/icons/sequence_histogram.svg"),
    (91.5, 34.5, "3. 3D Organoids", "WT donor lines\n(N = 4 donors)", "assets/icons/embedded_organoid.svg"),
    (131.5, 34.5, "4. Isogenic KO", "CRISPR-Cas9 WT,\nRAD51C & BRCA2", "assets/icons/CRISPR_Cas9.svg"),
    (171.5, 34.5, "5. PARPi & PFS", "4PL viability &\nclinical survival", "assets/icons/96_well_plate_cells.svg"),
]

card_y = 9.0
card_h = 22.8

for idx, (cx, cw, step_title, step_desc, icon_path) in enumerate(workflow_steps):
    card_kwargs = dict(
        stroke="#E2E8F0",
        fill=CARD_BG,
        width=0.45,
        radius=1.5,
        label="auto" if idx == 0 else None,
    )
    if idx == 0:
        card_kwargs.update(label_x=5.8, label_y=3.2)
    fig.rect(cx, card_y, cw, card_h, **card_kwargs)
    fig.image(
        icon_path,
        x=cx + 3.5,
        y=card_y + 1.4,
        w=cw - 7.0,
        h=11.0,
        fit="contain",
        label=None,
    )
    mid_x = cx + 0.5 * cw
    fig.text(step_title, x=mid_x, y=card_y + 13.4, size=6.2, weight="bold", color=INK, align="center")
    fig.text(step_desc, x=mid_x, y=card_y + 16.6, size=5.7, color="#475569", align="center")

# Stage connectors (clean flow arrows between modules)
for ax_x1, ax_x2 in ((45.3, 49.2), (85.3, 90.7), (126.8, 130.7), (166.8, 170.7)):
    fig.arrow(ax_x1, card_y + 7.2, ax_x2, card_y + 7.2, width=0.6, color=SLATE, head=1.25)
_ = TEAL

# ---------------------------------------------------------------------------
# Row 2 (b-c): Stratified Alluvial Sankey + pyCirclize Genome Circos
# ---------------------------------------------------------------------------
fig.panel("panels/sankey.py", function="draw_sankey", x=9.0, y=37.5, w=127.0, h=57.5)
fig.image("assets/circos_genome.pdf", x=141.0, y=37.5, w=65.0, h=57.5, fit="contain", label="auto")

# ---------------------------------------------------------------------------
# Row 3 (d-f): GWAS Manhattan, QQ plot, and COSMIC SBS3 mutational spectrum
# ---------------------------------------------------------------------------
fig.panel("panels/genomics_pop.py", function="draw_manhattan", x=9.0, y=99.5, w=85.0, h=47.0)
fig.panel("panels/genomics_pop.py", function="draw_qq", x=99.0, y=99.5, w=43.0, h=47.0)
fig.panel("panels/genomics_pop.py", function="draw_sbs96", x=147.0, y=99.5, w=59.0, h=47.0)

# ---------------------------------------------------------------------------
# Row 4 (g-i): Differential RNA-seq Volcano, N=240 PCA, and Enrichment Dot Plot
# ---------------------------------------------------------------------------
fig.panel("panels/transcriptomics.py", function="draw_volcano", x=9.0, y=151.0, w=61.0, h=48.0)
fig.panel("panels/transcriptomics.py", function="draw_pca", x=75.0, y=151.0, w=55.0, h=48.0)
fig.panel("panels/transcriptomics.py", function="draw_enrichment", x=135.0, y=151.0, w=71.0, h=48.0)

# ---------------------------------------------------------------------------
# Row 5 (j-l): Decoupled stats.json Experimental Biology + Clinical Survival
# ---------------------------------------------------------------------------
fig.panel("panels/experimental_clinical.py", function="draw_superplot", x=9.0, y=203.5, w=55.0, h=56.0)
fig.panel("panels/experimental_clinical.py", function="draw_dose_response", x=69.0, y=203.5, w=62.0, h=56.0)
fig.panel("panels/experimental_clinical.py", function="draw_survival", x=136.0, y=203.5, w=70.0, h=56.0)
