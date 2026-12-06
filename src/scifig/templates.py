"""Reusable scientific-figure template catalog and scaffolding."""

from __future__ import annotations

import json
from collections.abc import Sequence
from copy import deepcopy
from pathlib import Path
from typing import Any

import yaml

from .contract import new_contract, save_contract, validate_contract
from .palette import (
    bind_palette_to_contract,
    canonical_palette_sha256,
    load_paper_palette,
)
from .render_spec import save_render_spec
from .resource_loader import load_domain_profile, resource_json
from .stats.schema import canonical_stats_sha256, load_stats_result

_BIOMEDICAL_CATEGORIES: frozenset[str] = frozenset(
    {
        "experimental",
        "clinical",
        "oncology",
        "genomics",
        "genetics",
        "omics",
        "single-cell",
        "phylogenetics",
        "distribution",
    }
)

_MANUSCRIPT_PURPOSES: frozenset[str] = frozenset({"manuscript", "report", "exploratory"})

_VALID_CONTRACT_OUTPUTS: frozenset[str] = frozenset(
    {"pdf", "svg", "png", "tif", "tiff", "pptx", "drawio", "mp4", "webm"}
)

_VALID_REPLICATE_STRUCTURES: frozenset[str] = frozenset(
    {"independent", "biological_and_technical", "repeated_measures", "clustered"}
)

_VALID_DOMAIN_CONTEXTS: frozenset[str] = frozenset(
    {"experimental", "clinical", "survival", "oncology", "genomics"}
)

_ERROR_BAR_NORMALIZE: dict[str, str] = {
    "sd": "SD",
    "mean_sd": "SD",
    "sem": "SEM",
    "mean_sem": "SEM",
    "iqr": "IQR",
    "median_iqr": "IQR",
    "ci95": "CI95",
    "mean_ci95": "CI95",
    "ci": "CI",
    "range": "range",
    "median_range": "range",
    "none": "none",
}

_DEFAULT_ERROR_BAR_BY_TEMPLATE: dict[str, str] = {
    "column-scatter": "SD",
    "summary-errorbar": "SD",
    "bar-points": "SD",
    "grouped-scatter": "SD",
    "superplot": "SD",
    "xy-kinetics": "SD",
    "dose-response": "SD",
    "distribution-box": "IQR",
    "distribution-violin": "IQR",
    "paired-change": "IQR",
    "estimation-plot": "CI95",
    "forest-simple": "CI95",
    "proportions-ci": "CI95",
    "kaplan-meier": "CI95",
    "bland-altman": "CI95",
}

_COMMON_MATPLOTLIB_OPTIONS: dict[str, str] = {
    "font_size": "Base typography size in pt (manuscript default: 10.0).",
    "axes_linewidth": "Axes spine linewidth in pt (default: 1.0 at <=13 pt, else 2.5).",
    "line_width": "Default plot line width in pt (default: 1.6 at <=13 pt, else 2.4).",
    "formats": "List of export formats (manuscript default: ['pdf', 'svg', 'png']).",
    "delimiter": "Input table delimiter ('\\t' or ',').",
    "domain_profile": "Non-locking domain conventions profile (e.g. 'biomedical' or None).",
    "palette_path": "Path to paper-palette.yaml/.json semantic color file.",
    "columns": "Mapping of canonical_col -> source_col for custom table headers.",
    "xlabel": "Custom x-axis label.",
    "ylabel": "Custom y-axis label.",
    "title": "Optional panel/figure title.",
}

_TEMPLATE_SPECIFIC_OPTIONS: dict[str, dict[str, str]] = {
    "calibration": {"bins": "Number of calibration probability bins (default: 10)."},
    "distribution-histogram": {"bins": "Number of histogram bins (default: 20)."},
    "distribution-box": {
        "group_order": "Explicit display order of group names.",
        "show_points": "Overlay deterministic raw points (default: True).",
        "layout": "Point layout: 'beeswarm', 'strip', or 'jitter'.",
        "colors": "Sequence of group hex colors.",
        "width": "Box width (default: 0.52).",
        "stats": "Validated stats.json path/payload for significance brackets.",
        "annotation_style": "Bracket formatting: 'explicit_p', 'stars', or 'none'.",
    },
    "distribution-violin": {
        "group_order": "Explicit display order of group names.",
        "show_points": "Overlay deterministic raw points (default: True).",
        "show_inner_box": "Show inner median/IQR marker (default: True).",
        "layout": "Point layout: 'beeswarm', 'strip', or 'jitter'.",
        "colors": "Sequence of group hex colors.",
        "stats": "Validated stats.json path/payload for significance brackets.",
        "annotation_style": "Bracket formatting: 'explicit_p', 'stars', or 'none'.",
    },
    "paired-change": {
        "state_order": "Ordered sequence of paired state/timepoint names.",
        "highlight_direction": "Color trajectories by increase/decrease (default: False).",
        "show_summary": "Overlay per-state summary & error bars (default: False).",
        "error_bar": "Summary uncertainty metric when show_summary=True ('SD', 'SEM', 'IQR', 'CI95').",
        "colors": "Sequence of group hex colors.",
        "stats": "Validated stats.json path/payload for significance brackets.",
        "annotation_style": "Bracket formatting: 'explicit_p', 'stars', or 'none'.",
    },
    "column-scatter": {
        "group_order": "Explicit display order of group names.",
        "layout": "Point layout: 'beeswarm', 'strip', or 'jitter'.",
        "error_bar": "Summary uncertainty metric: 'SD', 'SEM', 'CI95', 'IQR', 'range', or 'none'.",
        "summary": "Summary metric alias ('mean_sd', 'mean_sem', 'mean_ci95', 'median_iqr').",
        "show_points": "Display individual data points (default: True).",
        "colors": "Sequence of group hex colors.",
        "stats": "Validated stats.json path/payload for significance brackets.",
        "annotation_style": "Bracket formatting: 'explicit_p', 'stars', or 'none'.",
    },
    "summary-errorbar": {
        "group_order": "Explicit display order of group names.",
        "error_bar": "Required explicit uncertainty metric: 'SD', 'SEM', 'CI95', 'IQR', or 'range'.",
        "show_points": "Overlay individual points behind summary markers (default: False).",
        "colors": "Sequence of group hex colors.",
        "stats": "Validated stats.json path/payload for significance brackets.",
        "annotation_style": "Bracket formatting: 'explicit_p', 'stars', or 'none'.",
    },
    "bar-points": {
        "group_order": "Explicit display order of group names.",
        "error_bar": "Required explicit uncertainty metric: 'SD', 'SEM', 'CI95', 'IQR', or 'range'.",
        "zero_baseline": "Enforce zero baseline on value axis (default: True).",
        "show_points": "Overlay deterministic individual observations (default: True).",
        "colors": "Sequence of group hex colors.",
        "stats": "Validated stats.json path/payload for significance brackets.",
        "annotation_style": "Bracket formatting: 'explicit_p', 'stars', or 'none'.",
    },
    "grouped-scatter": {
        "group_order": "Explicit order of primary groups.",
        "subgroup_order": "Explicit order of subgroup levels.",
        "layout": "Point layout: 'beeswarm', 'strip', or 'jitter'.",
        "error_bar": "Summary uncertainty metric: 'SD', 'SEM', 'CI95', 'IQR', or 'none'.",
        "colors": "Sequence of subgroup hex colors.",
        "stats": "Validated stats.json path/payload for significance brackets.",
        "annotation_style": "Bracket formatting: 'explicit_p', 'stars', or 'none'.",
    },
    "superplot": {
        "group_order": "Explicit display order of groups.",
        "replicate_order": "Explicit display order of biological replicates.",
        "error_bar": "Grand uncertainty metric across biological N: 'SD', 'SEM', 'CI95', 'IQR'.",
        "replicate_summary": "Biological-replicate aggregation: 'mean' or 'median'.",
        "replicate_colors": "Sequence of biological-replicate colors.",
        "stats": "Validated stats.json path/payload for significance brackets.",
        "annotation_style": "Bracket formatting: 'explicit_p', 'stars', or 'none'.",
    },
    "estimation-plot": {
        "group_order": "Explicit display order of groups.",
        "control": "Reference control group name (defaults to first group).",
        "effect": "Effect metric: 'mean_difference' or 'median_difference'.",
        "ci_level": "Bootstrap confidence level (default: 0.95).",
        "n_resamples": "Bootstrap resamples count (default: 2000).",
        "seed": "Deterministic bootstrap RNG seed (default: 0).",
        "effect_label": "Custom y-axis label for effect panel.",
        "colors": "Sequence of group hex colors.",
    },
    "xy-kinetics": {
        "group_order": "Explicit display order of series groups.",
        "error_bar": "Uncertainty metric per timepoint: 'SD', 'SEM', 'CI95', 'IQR'.",
        "band": "Draw shaded uncertainty ribbon instead of error bars (default: False).",
        "show_points": "Overlay raw replicate observations (default: False).",
        "colors": "Sequence of series hex colors.",
    },
    "dose-response": {
        "group_col": "Optional compound/group column name.",
        "group_order": "Explicit display order of compounds/groups.",
        "stats": "Validated dose-response stats.json path/payload with fitted Hill curve and IC50.",
        "log_x": "Use log10 concentration axis with explicit vehicle slot (default: True).",
        "error_bar": "Replicate uncertainty metric: 'SD', 'SEM', 'CI95', 'IQR'.",
        "show_ic50": "Annotate fitted IC50/EC50 drop-line (default: True).",
        "colors": "Sequence of compound hex colors.",
    },
    "kaplan-meier": {
        "stats": "Validated survival stats.json path/payload for CI bands and log-rank p-value.",
        "show_censoring": "Display '+' censoring tick marks (default: True).",
        "show_ci": "Display Greenwood/log-log confidence ribbons.",
        "show_risk_table": "Render aligned at-risk patient counts below curve (enabled by default in template init; pass --opt show_risk_table=false to disable).",
        "show_p": "Annotate explicit log-rank p-value when stats is supplied (default: True).",
        "annotation_style": "Mandatory 'explicit_p' or 'none' for survival figures.",
        "group_order": "Explicit display order of strata/arms.",
        "colors": "Mapping or sequence of arm hex colors.",
        "risk_table_times": "Explicit timepoints for the at-risk table.",
    },
    "forest-simple": {
        "null_value": "Reference null line (1.0 for ratios, 0.0 for differences).",
        "log_scale": "Use logarithmic x-axis (requires strictly positive values).",
        "measure": "Effect measure header (e.g. 'HR', 'OR', 'RR', 'MD').",
        "show_table": "Display aligned Estimate (95% CI) / p / n text columns (default: True).",
        "digits": "Decimal precision for formatted estimates (default: 2).",
        "colors": "Sequence of row colors.",
    },
    "bland-altman": {
        "percent_diff": "Plot 100*(m1-m2)/mean instead of raw difference (default: False).",
        "stats": "Validated agreement stats.json path/payload.",
        "show_ci": "Shade 95% CI bands around bias and limits of agreement (default: True).",
        "loa_multiplier": "Limits of agreement SD multiplier (default: 1.96).",
        "col1": "Explicit column name for method 1.",
        "col2": "Explicit column name for method 2.",
        "color": "Scatter point hex color.",
    },
    "waterfall": {
        "sort": "Sort order: 'descending', 'ascending', or 'none'.",
        "recist_lines": "Draw +20% PD and -30% PR RECIST thresholds (default: True).",
        "show_patient_labels": "Show patient ID x-tick labels.",
        "colors": "Mapping of response/group -> hex color or sequence.",
    },
    "swimmer": {
        "sort": "Sort order: 'descending', 'ascending', or 'none'.",
        "colors": "Mapping of group -> hex color or sequence.",
    },
    "spider-trajectory": {
        "recist_lines": "Draw +20% PD and -30% PR reference lines (default: True).",
        "colors": "Mapping of group -> hex color or sequence.",
    },
    "proportions-ci": {
        "ci_method": "Binomial CI method: 'wilson' or 'clopper_pearson'.",
        "ci_level": "Confidence level (default: 0.95).",
        "stats": "Validated stats.json path/payload for pairwise p-value brackets.",
        "style": "Display style: 'point' or 'bar'.",
        "show_counts": "Annotate explicit k/n denominators (default: True).",
        "annotation_style": "P-value formatting: 'explicit_p', 'stars', or 'none'.",
        "colors": "Mapping of group -> hex color or sequence.",
    },
    "volcano": {
        "preset": "Differential expression column preset: 'deseq2', 'edger', or 'limma'.",
        "fc_threshold": "Absolute log2 fold-change threshold (default: 1.0).",
        "alpha": "Adjusted p-value significance cutoff (default: 0.05).",
        "top_n": "Number of top significant genes to label (default: 10).",
        "highlight_genes": "Explicit list of gene symbols to annotate.",
        "p_zero_cap": "Finite positive floor for padj == 0 points.",
        "colors": "Mapping with optional 'up', 'down', 'ns' hex colors.",
    },
    "ma-plot": {
        "preset": "Differential expression column preset: 'deseq2', 'edger', or 'limma'.",
        "alpha": "Adjusted p-value significance cutoff (default: 0.05).",
        "fc_threshold": "Absolute log2 fold-change threshold (default: 0.0).",
        "top_n": "Number of top significant genes to label (default: 0).",
        "highlight_genes": "Explicit list of gene symbols to annotate.",
        "log_expr": "Apply log10(x + 1) transform to mean expression axis.",
        "colors": "Mapping with optional 'up', 'down', 'ns' hex colors.",
    },
    "manhattan": {
        "genome_wide": "Genome-wide significance threshold (default: 5e-8).",
        "suggestive": "Suggestive threshold (default: 1e-5).",
        "rasterize_threshold": "Rasterize scatter cloud above N points (default: 5000).",
        "p_zero_cap": "Finite positive floor for p == 0 points.",
        "top_n": "Number of top hit SNPs to label (default: 0).",
        "colors": "Two-color sequence for alternating chromosomes.",
    },
    "qq-plot": {
        "show_lambda_gc": "Annotate genomic inflation factor lambda_GC (default: True).",
        "show_ci": "Draw 95% beta order-statistic confidence band (default: True).",
        "rasterize_threshold": "Rasterize scatter cloud above N points (default: 5000).",
        "p_zero_cap": "Finite positive floor for p == 0 points.",
        "color": "Point hex color.",
    },
    "pca-variance": {
        "pc_x": "Principal component for x-axis (default: 1).",
        "pc_y": "Principal component for y-axis (default: 2).",
        "variance_explained": "Sequence of variance ratios/percentages for axis labels & scree.",
        "show_scree": "Add adjacent scree variance panel (default: False).",
        "show_ellipses": "Overlay 95% covariance ellipses per group (default: False).",
        "colors": "Sequence of group hex colors.",
    },
    "mutational-spectrum": {
        "mode": "'counts' or 'frequency'.",
        "normalize": "Boolean shortcut overriding mode ('frequency' if True).",
        "allow_missing": "Allow partial SBS96 tables with explicit warning (default: False).",
        "class_colors": "Optional mapping of 6 substitution classes -> hex colors.",
    },
    "enrichment-dotplot": {
        "top_n": "Maximum number of top enriched terms to plot (default: 20).",
        "p_zero_cap": "Finite positive floor for padj == 0 terms.",
        "cmap": "Matplotlib colormap for -log10(padj) (default: 'viridis').",
        "sort_by": "Sort order: 'padj', 'x', or 'count'.",
        "max_label_chars": "Truncate long term labels beyond N chars (default: 45).",
    },
    "forest-advanced": {
        "title": "Forest plot heading.",
        "null_value": "Vertical reference line (default: 1.0).",
        "log_scale": "Plot x-axis on log scale.",
        "is_summary": "Boolean list marking summary rows.",
    },
    "heatmap": {
        "name": "Colorbar legend title.",
        "cluster_rows": "Hierarchical row clustering (default: True).",
        "cluster_columns": "Hierarchical column clustering (default: True).",
        "show_row_names": "Show row labels (default: True).",
        "show_column_names": "Show column labels (default: True).",
        "row_split": "Integer number of row clusters/splits.",
        "column_split": "Integer number of column clusters/splits.",
    },
    "multiomics-heatmap": {
        "name": "Colorbar legend title.",
        "cluster_rows": "Hierarchical row clustering (default: True).",
        "cluster_columns": "Hierarchical column clustering (default: True).",
        "column_split_field": "Column name in inputs.top_annotation for column splitting.",
        "row_split_field": "Column name in inputs.row_annotation for row splitting.",
    },
    "oncoprint": {
        "alteration_colors": "Mapping of alteration type -> hex color.",
        "show_pct": "Show gene alteration percentages (default: True).",
        "remove_empty_columns": "Drop samples without alterations (default: True).",
        "remove_empty_rows": "Drop unaltered genes (default: True).",
    },
    "genomic-tracks": {
        "region": "Genomic locus string (e.g. 'chr17:7661779-7687550').",
        "title": "Optional tracks header.",
        "trackLabelFraction": "Fraction of figure width reserved for track labels.",
    },
    "circos-sv": {
        "space": "Angular gap between sectors in degrees.",
        "start_degree": "Starting angle in degrees.",
        "end_degree": "Ending angle in degrees.",
    },
    "upset": {
        "sets": "List of logical set membership column names.",
        "min_size": "Minimum intersection cardinality to include.",
        "width_ratio": "Set size panel relative width ratio.",
    },
    "maf-oncoplot": {"args": "Dictionary of maftools::oncoplot arguments."},
    "maf-lollipop": {"args": "Dictionary of maftools::lollipopPlot arguments (e.g. gene)."},
    "cohort-flow": {
        "delimiter": "Node/edge table delimiter ('\\t' or ',').",
        "orientation": "Layout flow orientation: 'vertical' or 'horizontal'.",
    },
    "ml-architecture": {
        "delimiter": "Node/edge table delimiter ('\\t' or ',').",
        "orientation": "Layout flow orientation: 'horizontal' or 'vertical'.",
    },
    "mechanism-workflow": {
        "delimiter": "Node/edge table delimiter ('\\t' or ',').",
        "orientation": "Layout flow orientation: 'horizontal' or 'vertical'.",
    },
    "fignimble_multipanel": {
        "strict_preflight": "Fail if preflight detects collisions or overflow.",
        "domain_profile": "Non-locking domain profile (e.g. 'biomedical').",
        "palette_path": "Path to paper-palette.yaml/.json.",
        "style_overrides": "Explicit Matplotlib rcParam / Style overrides.",
    },
    "consort-flow": {
        "steps": "Declarative list of {kind: box|side_box|split|combine, text|texts} steps.",
        "orders": "Column-to-label mapping when building from tabular cohort data.",
        "side_box": "List of exclusion column names for side boxes.",
        "allocation": "Column name encoding randomized allocation arms.",
        "font_pt": "Consort box text size in pt (default: 7.0).",
        "pad_u": "Padding units around box text (default: 1.8).",
        "stroke_linejoin": "SVG polyline join style (default: 'miter').",
    },
    "alluvial-flow": {
        "axes": "Ordered list of >=2 stage column names (required).",
        "weight": "Count/mass column name (default: 'n').",
        "fill": "Column controlling alluvium ribbon color.",
        "expected_total": "Optional exact expected cohort total enforced via stopifnot().",
        "alpha": "Ribbon transparency (default: 0.78).",
    },
    "lollipop-dumbbell": {
        "columns": "Mapping for category, value, and optional value2 columns.",
        "xlabel": "Custom x-axis label.",
        "ylabel": "Custom y-axis label.",
        "title": "Optional title.",
        "formats": "Output format list (e.g. ['svg', 'pdf', 'png']).",
    },
    "raincloud": {
        "columns": "Mapping for group and value columns.",
        "xlabel": "Custom x-axis label.",
        "ylabel": "Custom y-axis label.",
        "formats": "Output format list (e.g. ['svg', 'pdf', 'png']).",
    },
    "ridgeline": {
        "columns": "Mapping for group and value columns.",
        "xlabel": "Custom x-axis label.",
        "ylabel": "Custom y-axis label.",
        "formats": "Output format list (e.g. ['svg', 'pdf', 'png']).",
    },
    "decision-curve-analysis": {
        "formula": "Model formula for dcurves::dca (default: 'outcome ~ risk_score').",
        "formats": "Output format list (e.g. ['svg', 'pdf', 'png']).",
    },
    "calibration-curve-r": {
        "columns": "Mapping for prob and outcome columns.",
        "bins": "Number of calibration probability bins (default: 10).",
        "formats": "Output format list (e.g. ['svg', 'pdf', 'png']).",
    },
    "causal-dag": {
        "edges": "Non-empty list of {from, to} causal edge objects (required).",
        "seed": "Deterministic layout seed (default: 42).",
        "formats": "Output format list (e.g. ['svg', 'pdf', 'png']).",
    },
    "contour-field": {
        "columns": "Mapping for x, y, and z scalar field columns.",
        "xlabel": "Custom x-axis label.",
        "ylabel": "Custom y-axis label.",
        "formats": "Output format list (e.g. ['svg', 'pdf', 'png']).",
    },
    "volcano-r": {
        "columns": "Mapping for gene, log2fc, and padj columns.",
        "fc_threshold": "Absolute log2 fold-change cutoff (default: 1.0).",
        "padj_threshold": "Adjusted p-value significance cutoff (default: 0.05).",
        "p_zero_cap": "Finite floor for exact padj == 0 (default: 1e-300).",
        "label_top_n": "Number of top genes to label via ggrepel (default: 10).",
    },
    "single-cell-umap": {
        "columns": "Mapping for x (UMAP_1), y (UMAP_2), and cluster columns.",
        "raster_dpi": "DPI for ggrastr::geom_point_rast point layer (default: 300).",
    },
    "scaling-law": {
        "columns": "Mapping for x, y, and optional group columns.",
        "xlabel": "Custom x-axis label.",
        "ylabel": "Custom y-axis label.",
    },
    "kaplan-meier-r": {
        "time": "Duration/time column name (default: 'time').",
        "status": "Event indicator column name (default: 'status').",
        "group": "Optional arm/strata column name.",
        "show_ci": "Draw confidence ribbons (default: True).",
        "show_censor": "Draw censor marks (default: True).",
        "show_risktable": "Attach aligned at-risk table (default: True).",
        "show_pvalue": "Annotate explicit log-rank p-value (stars forbidden by SII-06).",
    },
    "competing-risks": {
        "time": "Duration/time column name (default: 'time').",
        "status": "Competing-event factor column name (default: 'status').",
        "group": "Optional arm/strata column name.",
        "show_ci": "Draw confidence ribbons (default: True).",
        "show_risktable": "Attach aligned at-risk table (default: True).",
    },
    "subgroup-forest": {
        "columns": "Mapping for est, lower, and upper columns.",
        "table_columns": "Displayed text table column names.",
        "ci_column": "1-based index of the graphical CI column (default: 2).",
        "ref_line": "Vertical null reference line (default: 1.0).",
        "x_trans": "Axis transform ('none' or 'log').",
    },
    "network-graph": {
        "layout": "ggraph layout algorithm (default: 'stress').",
        "seed": "Deterministic layout seed (default: 42).",
        "directed": "Render directed edges with arrows (default: False).",
    },
    "shap-beeswarm": {
        "baseline": "Expected value / baseline scalar (default: 0.0).",
        "max_display": "Maximum features to display (default: 15).",
    },
    "shap-waterfall": {
        "baseline": "Expected value / baseline scalar (default: 0.0).",
        "row_id": "1-based sample row index to explain (default: 1).",
        "max_display": "Maximum features to display (default: 15).",
    },
    "phylogeny-multi-ring": {
        "layout": "Tree layout ('rectangular', 'circular', 'fan', 'slanted').",
        "rings": "Optional list of {column, geom: tile|bar, pwidth, offset} omics rings.",
        "tip_id_column": "Column matching tree tip labels (default: 'id').",
        "show_tiplab": "Display tip labels (default: True).",
    },
    "genomic-tracks-r": {
        "region": "Genomic locus string 'chrN:start-end' (required).",
        "assembly": "Reference genome assembly (default: 'hg38').",
    },
    "table1-demographics": {
        "by": "Stratifying arm/cohort column for gtsummary::tbl_summary.",
        "include": "Optional subset of variables to include.",
        "sparkline_column": "Optional list-column for gtExtras::gt_plt_sparkline.",
        "title": "Optional table header title.",
        "subtitle": "Optional table subtitle.",
    },
    "pipeline-metro": {
        "station_glyph": "nf-metro station marker style (default: 'dot').",
        "label_font_size": "Station label size in px (default: 13.0).",
        "formats": "Output format list (['svg'] or ['svg', 'pdf', 'png']).",
    },
    "hybrid-svg-multipanel": {
        "formats": "Output format list (default: ['svg', 'pdf', 'png']).",
        "export_modules": "Also emit standalone constitutive module SVGs/PDFs/PNGs (default: True).",
        "strict_qc": "Fail build on any QC finding (default: False).",
        "editorial_qc": "Enable opt-in editorial QC checks (default: False).",
        "check_parity": "Enable cross-format SVG/PDF/PNG parity check (default: False).",
    },
}

_COLUMN_ALIASES_BY_TEMPLATE: dict[str, dict[str, list[str]]] = {
    "distribution-box": {
        "group": ["group", "condition", "treatment", "arm", "category", "label", "x"],
        "value": ["value", "y", "response", "measurement", "score", "level"],
    },
    "distribution-violin": {
        "group": ["group", "condition", "treatment", "arm", "category", "label", "x"],
        "value": ["value", "y", "response", "measurement", "score", "level"],
    },
    "paired-change": {
        "subject": ["subject", "id", "patient", "sample", "donor", "pair"],
        "state": ["state", "condition", "timepoint", "time", "visit", "group"],
        "value": ["value", "y", "response", "measurement", "score"],
        "group": ["group", "arm", "cohort", "treatment"],
    },
    "column-scatter": {
        "group": ["group", "condition", "treatment", "arm", "category", "label", "x"],
        "value": ["value", "y", "response", "measurement", "score", "level"],
    },
    "summary-errorbar": {
        "group": ["group", "condition", "treatment", "arm", "category", "label", "x"],
        "value": ["value", "y", "response", "measurement", "score", "level"],
    },
    "bar-points": {
        "group": ["group", "condition", "treatment", "arm", "category", "label", "x"],
        "value": ["value", "y", "response", "measurement", "score", "level"],
    },
    "grouped-scatter": {
        "group": ["group", "factor", "condition", "x"],
        "subgroup": ["subgroup", "hue", "treatment", "subcondition", "arm", "series"],
        "value": ["value", "y", "response", "measurement", "score"],
    },
    "superplot": {
        "group": ["group", "condition", "treatment", "arm"],
        "replicate": ["replicate", "bio_rep", "biological_replicate", "rep", "experiment", "donor", "batch"],
        "value": ["value", "y", "response", "measurement", "score"],
    },
    "estimation-plot": {
        "group": ["group", "condition", "treatment", "arm", "category", "label", "x"],
        "value": ["value", "y", "response", "measurement", "score", "level"],
    },
    "xy-kinetics": {
        "x": ["x", "time", "t", "timepoint", "hour", "day"],
        "y": ["y", "value", "response", "measurement", "signal"],
        "group": ["group", "series", "condition", "treatment", "arm"],
    },
    "dose-response": {
        "dose": ["dose", "concentration", "conc", "x"],
        "response": ["response", "value", "viability", "inhibition", "y"],
        "group": ["group", "compound", "drug", "series", "treatment"],
    },
    "kaplan-meier": {
        "duration": ["duration"],
        "event": ["event"],
        "group": ["group", "arm", "treatment", "strata", "cohort"],
    },
    "bland-altman": {
        "m1": ["method1", "m1", "x", "rater1"],
        "m2": ["method2", "m2", "y", "rater2"],
    },
    "waterfall": {
        "patient": ["patient", "patient_id", "subject", "id", "label"],
        "change": ["change", "pct_change", "best_change", "value"],
        "response": ["response", "group", "arm", "subgroup"],
    },
    "swimmer": {
        "patient": ["patient", "patient_id", "subject", "id", "row"],
        "duration": ["duration", "time", "end"],
        "group": ["group"],
        "ongoing": ["ongoing"],
        "event_time": ["event_time"],
        "event_label": ["event_label"],
    },
    "spider-trajectory": {
        "patient": ["patient", "patient_id", "subject", "id"],
        "time": ["time", "week", "day", "visit", "x"],
        "change": ["change", "pct_change", "value", "y"],
        "group": ["group"],
    },
    "proportions-ci": {
        "group": ["group", "arm", "cohort", "category"],
        "events": ["events"],
        "total": ["total"],
        "event": ["event", "responder", "outcome", "status", "positive"],
    },
    "volcano": {
        "log2FoldChange": ["log2FoldChange", "logFC", "log2fc", "lfc", "fc"],
        "padj": ["padj", "FDR", "adj.P.Val", "p_adj", "qvalue", "pvalue", "p_value", "p"],
        "gene": ["gene", "symbol", "gene_name", "gene_id", "feature", "name", "id", "label"],
    },
    "ma-plot": {
        "baseMean": ["baseMean", "logCPM", "AveExpr", "mean_expr", "ave_expr", "expression", "A"],
        "log2FoldChange": ["log2FoldChange", "logFC", "log2fc", "lfc", "M"],
        "padj": ["padj", "FDR", "adj.P.Val", "p_adj", "qvalue", "pvalue", "p_value", "p"],
        "gene": ["gene", "symbol", "gene_name", "gene_id", "feature", "name", "id", "label"],
    },
    "manhattan": {
        "chromosome": ["chromosome", "chr", "chrom", "CHR", "#CHROM"],
        "position": ["position", "pos", "bp", "BP", "POS"],
        "pvalue": ["pvalue", "p_value", "p", "P", "pval", "padj"],
        "snp": ["snp", "SNP", "rsid", "variant", "marker", "id"],
    },
    "qq-plot": {
        "pvalue": ["pvalue", "p_value", "p", "P", "pval", "padj"],
    },
    "pca-variance": {
        "PC1": ["PC1", "pc1"],
        "PC2": ["PC2", "pc2"],
        "group": ["group", "condition", "cluster", "cohort", "arm", "class", "type"],
        "sample": ["sample", "sample_id", "id", "name", "label"],
    },
    "mutational-spectrum": {
        "channel": ["channel", "context", "trinucleotide", "mutation", "sbs96", "substitution"],
        "count": ["count", "counts", "value", "frequency", "freq", "n", "mutations"],
    },
    "enrichment-dotplot": {
        "term": ["term", "pathway", "description", "geneset", "go_term", "name", "id"],
        "gene_ratio": ["gene_ratio", "ratio", "GeneRatio", "NES", "nes", "enrichment_score", "fold_enrichment", "score"],
        "count": ["count", "Count", "size", "gene_count", "n_genes", "set_size", "overlap"],
        "padj": ["padj", "p_adj", "p.adjust", "FDR", "fdr", "qvalue", "q_value", "adj_p", "pvalue", "p"],
    },
}


def _normalize_error_bar_type(raw: str) -> str:
    key = str(raw).strip().casefold()
    if key in _ERROR_BAR_NORMALIZE:
        return _ERROR_BAR_NORMALIZE[key]
    raise ValueError(
        f"Unsupported error_bar_type {raw!r}; expected one of "
        "['SD', 'SEM', 'IQR', 'CI95', 'CI', 'range', 'none']"
    )


def _normalize_annotation_style(raw: str | None) -> str:
    if raw is None:
        return "explicit_p"
    key = str(raw).strip().casefold()
    if key in {"explicit_p", "stars", "none"}:
        return key
    raise ValueError(
        f"Unsupported annotation_style {raw!r}; expected one of ['explicit_p', 'stars', 'none']"
    )


def _default_error_bar_type(template_id: str | None) -> str:
    if template_id is None:
        return "none"
    return _DEFAULT_ERROR_BAR_BY_TEMPLATE.get(template_id, "none")


def load_template_catalog() -> dict[str, Any]:
    payload = resource_json("template_catalog.json")
    if payload.get("schema_version") != 1 or not isinstance(payload.get("templates"), list):
        raise ValueError("unsupported template catalog")
    return payload


def list_templates(*, category: str | None = None, status: str | None = None) -> list[dict[str, Any]]:
    items = load_template_catalog()["templates"]
    if category:
        items = [item for item in items if item.get("category") == category]
    if status:
        items = [item for item in items if item.get("status") == status]
    return [deepcopy(item) for item in items]


def get_template(template_id: str) -> dict[str, Any]:
    matches = [item for item in load_template_catalog()["templates"] if item.get("id") == template_id]
    if len(matches) != 1:
        raise KeyError(f"unknown or ambiguous template: {template_id}")
    return deepcopy(matches[0])


def get_template_details(template_id: str) -> dict[str, Any]:
    """Return template catalog entry enriched with options, column aliases, and CLI usage."""

    details = get_template(template_id)
    renderer = details["renderer_id"]
    specific = _TEMPLATE_SPECIFIC_OPTIONS.get(template_id, {})
    if renderer == "matplotlib":
        accepted_options = {**_COMMON_MATPLOTLIB_OPTIONS, **specific}
    else:
        accepted_options = dict(specific)

    if template_id in _COLUMN_ALIASES_BY_TEMPLATE:
        column_aliases = deepcopy(_COLUMN_ALIASES_BY_TEMPLATE[template_id])
    else:
        cols = list(details.get("required_columns") or []) + list(details.get("optional_columns") or [])
        column_aliases = {str(col): [str(col)] for col in cols}

    if renderer == "fignimble":
        cli_example = (
            f"scifig template init {template_id} fig1 --out-dir .scifig/figures/fig1 "
            '--claim "Primary figure claim" && '
            "scifig render .scifig/figures/fig1/render.yaml --contract .scifig/figures/fig1/contract.yaml --execute"
        )
    elif renderer == "svg-compose":
        cli_example = (
            f"scifig template init {template_id} fig1 --out-dir .scifig/figures/fig1 "
            '--claim "Hybrid multi-backend vector plate" && '
            "scifig compose build .scifig/figures/fig1/compose.yaml --out-dir results/fig1 --editorial-qc --check-parity"
        )
    elif renderer == "nf-metro":
        cli_example = (
            f"scifig template init {template_id} fig1 --out-dir .scifig/figures/fig1 "
            '--data pipeline.mmd --claim "Bioinformatics pipeline topology" && '
            "scifig render .scifig/figures/fig1/render.yaml --contract .scifig/figures/fig1/contract.yaml --execute"
        )
    elif renderer == "drawio-vector":
        cli_example = (
            f"scifig template init {template_id} fig1 --out-dir .scifig/figures/fig1 "
            '--data nodes.tsv --claim "Diagram overview" && '
            "scifig render .scifig/figures/fig1/render.yaml --contract .scifig/figures/fig1/contract.yaml"
        )
    elif renderer == "matplotlib":
        sample_data = "data.tsv"
        cli_example = (
            f"scifig template init {template_id} fig1 --out-dir .scifig/figures/fig1 "
            f'--data {sample_data} --claim "Primary figure claim" && '
            "scifig render .scifig/figures/fig1/render.yaml --contract .scifig/figures/fig1/contract.yaml --execute"
        )
    else:
        req_in = details.get("required_input")
        data_hint = (
            "cohort.maf"
            if req_in == "maf"
            else (
                "tree.nwk"
                if req_in == "tree" or req_in == ["tree"]
                else (
                    "matrix.tsv"
                    if req_in == "matrix" or req_in == ["matrix"]
                    else "data.tsv"
                )
            )
        )
        cli_example = (
            f"scifig template init {template_id} fig1 --out-dir .scifig/figures/fig1 "
            f'--data {data_hint} --claim "Primary figure claim" && '
            "scifig render .scifig/figures/fig1/render.yaml --contract .scifig/figures/fig1/contract.yaml"
        )

    details["accepted_options"] = accepted_options
    details["column_aliases"] = column_aliases
    details["cli_example"] = cli_example
    return details


def bind_stats_to_contract(
    contract: dict[str, Any],
    stats_path: str | Path,
    *,
    template_id: str | None = None,
    error_bar_type: str | None = None,
    annotation_style: str | None = None,
) -> dict[str, Any]:
    """Bind a stats.json path and its verified provenance/design metadata onto a Figure Contract."""

    stats_ref = str(stats_path).strip()
    if not stats_ref:
        raise ValueError("stats_path must not be empty")

    bound = deepcopy(contract)
    stats_sec = dict(bound.get("statistics") or {})
    stats_sec["stats_file"] = stats_ref
    stats_sec.pop("results_file", None)

    if error_bar_type is not None:
        stats_sec["error_bar_type"] = _normalize_error_bar_type(error_bar_type)
    elif not stats_sec.get("error_bar_type"):
        stats_sec["error_bar_type"] = _default_error_bar_type(template_id)

    if annotation_style is not None:
        stats_sec["annotation_style"] = _normalize_annotation_style(annotation_style)
    elif not stats_sec.get("annotation_style"):
        stats_sec["annotation_style"] = "explicit_p"

    stats_file_obj = Path(stats_ref)
    if stats_file_obj.is_file():
        payload = load_stats_result(stats_file_obj)
        stats_sec["stats_sha256"] = canonical_stats_sha256(payload)

        design = payload.get("design") if isinstance(payload.get("design"), dict) else {}
        params = payload.get("parameters") if isinstance(payload.get("parameters"), dict) else {}
        comparisons = payload.get("comparisons") if isinstance(payload.get("comparisons"), list) else []

        exp_unit = design.get("experimental_unit")
        if isinstance(exp_unit, str) and exp_unit.strip():
            stats_sec["experimental_unit"] = exp_unit.strip()

        paired = design.get("paired")
        if isinstance(paired, bool):
            stats_sec["paired"] = paired

        rep_struct = design.get("replicate_structure")
        if isinstance(rep_struct, str) and rep_struct in _VALID_REPLICATE_STRUCTURES:
            stats_sec["replicate_structure"] = rep_struct

        dom_ctx = design.get("domain_context")
        if isinstance(dom_ctx, str) and dom_ctx in _VALID_DOMAIN_CONTEXTS:
            stats_sec["domain_context"] = dom_ctx

        norm_gate = params.get("normality_gate_used")
        if isinstance(norm_gate, bool):
            stats_sec["normality_gate_used"] = norm_gate

        alpha_val = params.get("alpha")
        if alpha_val is None and comparisons and isinstance(comparisons[0], dict):
            alpha_val = comparisons[0].get("alpha")
        if (
            isinstance(alpha_val, (int, float))
            and not isinstance(alpha_val, bool)
            and 0.0 < float(alpha_val) < 1.0
        ):
            stats_sec["alpha"] = float(alpha_val)

        tests: list[str] = []
        primary_method = payload.get("method")
        if isinstance(primary_method, str) and primary_method.strip():
            tests.append(primary_method.strip())
        posthoc_method = params.get("posthoc_method")
        if isinstance(posthoc_method, str) and posthoc_method.strip():
            pm = posthoc_method.strip()
            if pm not in tests:
                tests.append(pm)
        if tests:
            stats_sec["tests_declared"] = tests

        mtc = params.get("correction")
        if not (isinstance(mtc, str) and mtc.strip()):
            for comp in comparisons:
                if isinstance(comp, dict) and isinstance(comp.get("adjustment_method"), str):
                    cand = comp["adjustment_method"].strip()
                    if cand:
                        mtc = cand
                        break
        if isinstance(mtc, str) and mtc.strip():
            stats_sec["multiple_testing_correction"] = mtc.strip()

    bound["statistics"] = stats_sec
    validate_contract(bound)
    return bound


_SVG_FIRST_RENDERERS: frozenset[str] = frozenset(
    {
        "ggplot2-r",
        "consort-r",
        "ggalluvial-r",
        "ggsurvfit-r",
        "forestploter-r",
        "ggraph-r",
        "shapviz-r",
        "ggtree-r",
        "plotgardener-r",
        "nf-metro",
        "svg-compose",
    }
)


def _placeholder_inputs(template: dict[str, Any], data: str | None) -> dict[str, Any]:
    renderer = template["renderer_id"]
    tid = template["id"]
    if renderer == "matplotlib":
        return {"data": data or "REPLACE_WITH_DATA.tsv"}
    if tid in {"heatmap", "multiomics-heatmap", "oncoprint"}:
        return {"matrix": data or "REPLACE_WITH_MATRIX.tsv"}
    if renderer == "drawio-vector":
        return {
            "nodes": data or "REPLACE_WITH_NODES.tsv",
            "edges": "REPLACE_WITH_EDGES.tsv",
        }
    if tid == "genomic-tracks":
        return {
            "tracks": [
                {
                    "section": "genes",
                    "file": data or "REPLACE_WITH_TRACK_FILE",
                    "title": "Genes",
                }
            ]
        }
    if tid == "genomic-tracks-r" or renderer == "plotgardener-r":
        return {
            "tracks": [
                {
                    "type": "signal",
                    "file": data or "REPLACE_WITH_SIGNAL.tsv",
                    "label": "Signal",
                }
            ]
        }
    if tid == "circos-sv":
        return {
            "sectors": data or "REPLACE_WITH_SECTORS.tsv",
            "links": "REPLACE_WITH_LINKS.tsv",
        }
    if tid == "upset":
        return {"data": data or "REPLACE_WITH_DATA.tsv"}
    if tid.startswith("maf-"):
        return {"maf": data or "REPLACE_WITH_COHORT.maf"}
    if renderer == "fignimble":
        return {"figure": data or "fig.py"}
    if renderer == "svg-compose":
        return {"compose_spec": data or "compose.yaml"}
    if renderer == "nf-metro":
        return {"mermaid": data or "REPLACE_WITH_PIPELINE.mmd"}
    if renderer == "ggraph-r":
        return {"edges": data or "REPLACE_WITH_EDGES.tsv"}
    if renderer == "shapviz-r":
        return {
            "shap_matrix": data or "REPLACE_WITH_SHAP.tsv",
            "feature_matrix": "REPLACE_WITH_FEATURES.tsv",
        }
    if renderer == "ggtree-r":
        return {"tree": data or "REPLACE_WITH_TREE.nwk"}
    if tid == "causal-dag":
        return {}
    return {"data": data or "REPLACE_WITH_DATA.tsv"}


def _default_options(template: dict[str, Any]) -> dict[str, Any]:
    tid = template["id"]
    renderer = template["renderer_id"]
    if renderer == "matplotlib":
        opts: dict[str, Any] = {"template_id": tid, "delimiter": "\t"}
        if tid == "kaplan-meier":
            opts["show_risk_table"] = True
        return opts
    if renderer == "fignimble":
        return {"strict_preflight": False}
    if renderer == "svg-compose":
        return {"formats": ["svg", "pdf", "png"], "export_modules": True}
    if renderer == "nf-metro":
        return {"station_glyph": "dot", "formats": ["svg"]}
    if renderer == "consort-r":
        return {
            "orders": {
                "trialno": "Assessed for eligibility",
                "exc1": "Excluded",
                "arm": "Randomized",
            },
            "side_box": ["exc1"],
            "allocation": "arm",
            "font_pt": 7.0,
        }
    if renderer == "ggalluvial-r":
        return {"axes": ["stage1", "stage2"], "weight": "n"}
    if renderer == "ggsurvfit-r":
        return {
            "time": "time",
            "status": "status",
            "show_ci": True,
            "show_censor": True,
            "show_risktable": True,
            "show_pvalue": False,
        }
    if renderer == "forestploter-r":
        return {
            "table_columns": ["Subgroup", "HR (95% CI)"],
            "ci_column": 2,
            "ref_line": 1.0,
            "x_trans": "log",
        }
    if renderer == "ggraph-r":
        return {"layout": "stress", "seed": 42}
    if renderer == "shapviz-r":
        return {"baseline": 0.0, "row_id": 1, "max_display": 15}
    if renderer == "ggtree-r":
        return {"layout": "rectangular", "show_tiplab": True}
    if renderer == "plotgardener-r":
        return {"region": "chr7:55000000-55200000", "assembly": "hg38"}
    if renderer == "gt-table-r":
        return {"by": "arm"}
    if tid == "causal-dag":
        return {
            "edges": [
                {"from": "Confounder", "to": "Exposure"},
                {"from": "Confounder", "to": "Outcome"},
                {"from": "Exposure", "to": "Outcome"},
            ],
            "seed": 42,
        }
    if tid == "decision-curve-analysis":
        return {"formula": "outcome ~ risk_score"}
    if tid == "genomic-tracks":
        return {"region": "REPLACE_WITH_chr:start-end"}
    if tid == "upset":
        return {"sets": ["SET_A", "SET_B"]}
    if tid == "oncoprint":
        return {
            "alteration_colors": {
                "SNV": "#0F4D92",
                "AMP": "#B64342",
                "DEL": "#3775BA",
            }
        }
    if tid.startswith("maf-"):
        return {"args": {}}
    if renderer == "drawio-vector":
        return {
            "delimiter": "\t",
            "orientation": "vertical" if tid == "cohort-flow" else "horizontal",
        }
    return {}


def _write_fignimble_scaffold(root: Path, figure_id: str) -> tuple[Path, list[Path]]:
    panels_dir = root / "panels"
    panels_dir.mkdir(parents=True, exist_ok=True)
    panel_a = panels_dir / "panel_a.py"
    panel_b = panels_dir / "panel_b.py"
    fig_py = root / "fig.py"

    panel_a.write_text(
        '"""Panel A scaffold — replace synthetic series with verified analysis outputs."""\n\n'
        "def draw(fig):\n"
        "    ax = fig.add_subplot()\n"
        "    x = [0, 1, 2, 3, 4]\n"
        "    ax.plot(x, [0.15, 0.35, 0.62, 0.78, 0.91], marker='o', label='Cohort A')\n"
        "    ax.plot(x, [0.10, 0.24, 0.41, 0.56, 0.69], marker='s', label='Cohort B')\n"
        "    ax.set(xlabel='Synthetic timepoint', ylabel='Synthetic metric')\n"
        "    ax.legend()\n",
        encoding="utf-8",
    )
    panel_b.write_text(
        '"""Panel B scaffold — replace synthetic summary with verified analysis outputs."""\n\n'
        "def draw(fig):\n"
        "    ax = fig.add_subplot()\n"
        "    groups = ['Ctrl', 'Arm 1', 'Arm 2']\n"
        "    values = [0.42, 0.68, 0.84]\n"
        "    ax.bar(groups, values)\n"
        "    ax.set(ylabel='Synthetic score')\n",
        encoding="utf-8",
    )
    fig_py.write_text(
        f'"""Double-column (180 mm) Fignimble multipanel scaffold for {figure_id}."""\n\n'
        "from fignimble import Figure, Labels, Panel, Row, Style\n\n"
        "fig = Figure(\n"
        "    width=180,\n"
        "    height=90,\n"
        "    style=Style(\n"
        '        font="DejaVu Sans",\n'
        "        size=8,\n"
        "        linewidth=0.8,\n"
        '        labels=Labels(format="{})"),\n'
        "    ),\n"
        ")\n"
        "fig.layout(\n"
        "    Row(\n"
        '        Panel("panels/panel_a.py"),\n'
        '        Panel("panels/panel_b.py"),\n'
        "    ),\n"
        "    x=5,\n"
        "    y=6,\n"
        "    w=170,\n"
        "    h=78,\n"
        "    gap=8,\n"
        ")\n",
        encoding="utf-8",
    )
    return fig_py, [panel_a, panel_b]


def _write_svg_compose_scaffold(root: Path, figure_id: str) -> Path:
    compose_yaml = root / "compose.yaml"
    payload = {
        "schema_version": 1,
        "figure_id": figure_id,
        "purpose": "manuscript",
        "layout": {
            "mode": "vertical_stack",
            "width_mm": 180.0,
            "gap_mm": 6.0,
            "margin_mm": [3.0, 3.0, 3.0, 3.0],
        },
        "panels": [
            {
                "id": "A",
                "label": "A",
                "backend": "r-svglite",
                "svg": "panels/panel_a.svg",
            },
            {
                "id": "B",
                "label": "B",
                "backend": "nf-metro",
                "svg": "panels/panel_b.svg",
            },
        ],
        "export": {
            "formats": ["svg", "pdf", "png"],
            "dpi": 300,
            "export_modules": True,
            "editorial_qc": True,
            "check_parity": True,
        },
    }
    compose_yaml.write_text(yaml.safe_dump(payload, sort_keys=False), encoding="utf-8")
    return compose_yaml


def init_template(
    template_id: str,
    figure_id: str,
    out_dir: str | Path,
    *,
    purpose: str = "manuscript",
    claim: str = "REPLACE_WITH_MAIN_SCIENTIFIC_CLAIM",
    results_question: str | None = None,
    data: str | Path | None = None,
    stats: str | Path | None = None,
    columns: dict[str, str] | None = None,
    xlabel: str | None = None,
    ylabel: str | None = None,
    title: str | None = None,
    error_bar: str | None = None,
    annotation_style: str | None = None,
    formats: Sequence[str] | None = None,
    domain_profile: str | None = None,
    palette: str | Path | None = None,
    delimiter: str | None = None,
    width_in: float | None = None,
    height_in: float | None = None,
    dpi: int | None = None,
    extra_options: dict[str, Any] | None = None,
) -> dict[str, Any]:
    template = get_template(template_id)
    root = Path(out_dir)
    root.mkdir(parents=True, exist_ok=True)
    defaults = template.get("default_output") or {}
    renderer = template["renderer_id"]
    if renderer == "drawio-vector":
        output_path = root / "diagram.drawio"
    elif renderer in _SVG_FIRST_RENDERERS:
        output_path = root / "output.svg"
    else:
        output_path = root / "output.pdf"

    formats_list: list[str] | None = None
    if formats is not None:
        cleaned_formats = [
            str(fmt).strip().lower().lstrip(".")
            for fmt in formats
            if str(fmt).strip()
        ]
        if cleaned_formats:
            formats_list = cleaned_formats

    if formats_list is not None:
        contract_outputs = [fmt for fmt in formats_list if fmt in _VALID_CONTRACT_OUTPUTS]
        if not contract_outputs:
            contract_outputs = ["pdf", "svg", "png"] if renderer == "matplotlib" else ["pdf"]
    elif renderer == "matplotlib":
        contract_outputs = ["pdf", "svg", "png"]
    elif renderer in _SVG_FIRST_RENDERERS:
        contract_outputs = ["svg", "pdf", "png"]
    elif renderer == "drawio-vector":
        contract_outputs = ["drawio", "svg"]
    else:
        contract_outputs = ["pdf"]

    contract = new_contract(
        figure_id,
        purpose=purpose,
        claim=claim,
        outputs=contract_outputs,
        figure_type=template["figure_type"],
        qc_level="draft",
    )
    if results_question:
        contract["claim"]["results_question"] = results_question
    contract["renderer"]["preferred"] = renderer
    contract["renderer"]["selected"] = renderer
    contract["renderer"]["selection_reason"] = f"template {template_id} default renderer"
    contract.setdefault("provenance", {})["template_id"] = template_id

    data_str = str(data) if data is not None else None
    if data_str and not data_str.startswith("REPLACE_WITH_"):
        contract.setdefault("data", {})["sources"] = [data_str]

    inputs = _placeholder_inputs(template, data_str)
    options = _default_options(template)

    if delimiter is not None:
        resolved_delim = (
            "\t"
            if delimiter in {"\\t", "tab"}
            else ("," if delimiter == "comma" else str(delimiter))
        )
        if renderer in {"matplotlib", "drawio-vector"} or "delimiter" in options:
            options["delimiter"] = resolved_delim
    elif data_str and data_str.lower().endswith(".csv") and renderer == "matplotlib":
        options["delimiter"] = ","

    if domain_profile is None:
        if template.get("category") in _BIOMEDICAL_CATEGORIES:
            contract["style"]["domain_profile"] = "biomedical"
            options["domain_profile"] = "biomedical"
    else:
        dp_clean = str(domain_profile).strip()
        if dp_clean and dp_clean.casefold() != "none":
            load_domain_profile(dp_clean)
            contract["style"]["domain_profile"] = dp_clean
            options["domain_profile"] = dp_clean

    if columns:
        options["columns"] = {str(k): str(v) for k, v in columns.items()}
    if xlabel is not None:
        options["xlabel"] = str(xlabel)
    if ylabel is not None:
        options["ylabel"] = str(ylabel)
    if title is not None:
        options["title"] = str(title)

    if error_bar is not None:
        eb_clean = str(error_bar).strip()
        if eb_clean.casefold() != "none":
            options["error_bar"] = eb_clean
    if annotation_style is not None:
        options["annotation_style"] = _normalize_annotation_style(annotation_style)

    if stats is not None:
        stats_str = str(stats)
        inputs["stats"] = stats_str
        options["stats"] = stats_str
        contract = bind_stats_to_contract(
            contract,
            stats_str,
            template_id=template_id,
            error_bar_type=error_bar,
            annotation_style=annotation_style,
        )
    elif error_bar is not None or annotation_style is not None:
        stats_sec = dict(contract.get("statistics") or {})
        if error_bar is not None:
            stats_sec["error_bar_type"] = _normalize_error_bar_type(error_bar)
        if annotation_style is not None:
            stats_sec["annotation_style"] = _normalize_annotation_style(annotation_style)
        contract["statistics"] = stats_sec

    if palette is not None:
        pal_path = Path(palette)
        if pal_path.is_file():
            pal_payload = load_paper_palette(pal_path)
            pal_ref = str(pal_path.resolve())
            if pal_payload.get("status") == "frozen":
                contract = bind_palette_to_contract(
                    pal_payload,
                    contract,
                    palette_reference=pal_ref,
                )
            else:
                style = contract.setdefault("style", {})
                style["paper_palette"] = pal_ref
                style["paper_palette_id"] = pal_payload["palette_id"]
                style["paper_palette_sha256"] = canonical_palette_sha256(pal_payload)
            options["palette_path"] = pal_ref
        else:
            contract.setdefault("style", {})["paper_palette"] = str(pal_path)
            options["palette_path"] = str(pal_path)

    extra_result: dict[str, Any] = {}
    if renderer == "fignimble":
        fig_py, panel_paths = _write_fignimble_scaffold(root, figure_id)
        inputs = {"figure": str(fig_py)}
        extra_result["figure"] = str(fig_py)
        extra_result["panels"] = [str(p) for p in panel_paths]
    elif renderer == "svg-compose" and data is None:
        compose_yaml = _write_svg_compose_scaffold(root, figure_id)
        inputs = {"compose_spec": str(compose_yaml)}
        extra_result["compose_spec"] = str(compose_yaml)

    output_block: dict[str, Any] = {
        "path": str(output_path),
        "width_in": float(width_in) if width_in is not None else defaults.get("width_in"),
        "height_in": float(height_in) if height_in is not None else defaults.get("height_in"),
        "dpi": int(dpi) if dpi is not None else defaults.get("dpi", 300),
    }

    if renderer == "matplotlib" and purpose in _MANUSCRIPT_PURPOSES:
        options["font_size"] = 10.0
        output_block["formats"] = list(formats_list) if formats_list is not None else ["pdf", "svg", "png"]
    elif formats_list is not None:
        output_block["formats"] = list(formats_list)

    if extra_options:
        options.update(dict(extra_options))

    contract_path = save_contract(contract, root / "contract.yaml")

    render_spec = {
        "schema_version": 1,
        "renderer_id": renderer,
        "figure_type": template["figure_type"],
        "inputs": inputs,
        "output": output_block,
        "options": options,
        "provenance": {"template_id": template_id},
        "notes": [
            "Template values are scaffolding only; verify scientific variables, exclusions, transformations, labels and statistics before rendering."
        ],
    }
    render_path = save_render_spec(render_spec, root / "render.yaml")

    metadata_path = root / "template.json"
    metadata_path.write_text(
        json.dumps(
            {"schema_version": 1, "template": template, "figure_id": figure_id},
            indent=2,
            ensure_ascii=False,
        )
        + "\n",
        encoding="utf-8",
    )
    required = template.get("required_columns") or template.get("required_input") or []
    optional = template.get("optional_columns") or template.get("optional_input") or []
    readme = root / "README.md"
    readme.write_text(
        f"# {figure_id}: {template_id}\n\n{template['description']}\n\n"
        f"- Category: `{template['category']}`\n"
        f"- Renderer: `{renderer}`\n"
        f"- Status: `{template['status']}`\n"
        f"- Required input/columns: `{required}`\n"
        f"- Optional input/columns: `{optional}`\n\n"
        "Edit `contract.yaml` and `render.yaml` before rendering. Placeholders beginning with `REPLACE_WITH_` are intentionally invalid until resolved.\n",
        encoding="utf-8",
    )
    return {
        "template_id": template_id,
        "contract": str(contract_path),
        "render_spec": str(render_path),
        "metadata": str(metadata_path),
        "readme": str(readme),
        **extra_result,
    }
