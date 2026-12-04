"""Core Matplotlib renderers for reusable clinical/genetic/experimental/model templates."""

from __future__ import annotations

import contextlib
import csv
import inspect
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import matplotlib as mpl
import matplotlib.pyplot as plt
import numpy as np

from .export import finalize_figure
from .palette import load_paper_palette
from .plots import (
    make_bar_with_points,
    make_bland_altman,
    make_box_plot,
    make_column_scatter,
    make_dose_response,
    make_enrichment_dotplot,
    make_estimation_plot,
    make_forest_plot,
    make_grouped_scatter,
    make_kaplan_meier,
    make_ma_plot,
    make_manhattan_plot,
    make_mutational_spectrum,
    make_paired_plot,
    make_pca_plot,
    make_proportions_plot,
    make_qq_plot,
    make_spider_plot,
    make_summary_errorbar,
    make_superplot,
    make_swimmer_plot,
    make_violin_plot,
    make_volcano_plot,
    make_waterfall_plot,
    make_xy_kinetics,
)
from .style import PALETTE, apply_publication_style


def _read_rows(path: str | Path, delimiter: str = "\t") -> list[dict[str, str]]:
    table_path = Path(path)
    resolved_delimiter = delimiter
    if delimiter == "\t" and str(table_path).lower().endswith(".csv"):
        with table_path.open("r", encoding="utf-8-sig", newline="") as probe:
            for line in probe:
                if line.strip():
                    if "\t" not in line and "," in line:
                        resolved_delimiter = ","
                    break
    with table_path.open("r", encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.DictReader(handle, delimiter=resolved_delimiter))
    if not rows:
        raise ValueError("template input table is empty")
    return rows


def _require(rows: list[dict[str, str]], columns: list[str]) -> None:
    missing = [col for col in columns if col not in rows[0]]
    if missing:
        raise ValueError(
            f"missing required column(s): {', '.join(missing)} "
            f"(found columns: {list(rows[0].keys())}; map columns via --col {missing[0]}=<column_name>)"
        )


def _binary(value: str) -> int:
    token = str(value).strip().casefold()
    if token in {"1", "true", "yes", "event", "positive", "pos"}:
        return 1
    if token in {"0", "false", "no", "censored", "negative", "neg"}:
        return 0
    raise ValueError(f"cannot interpret binary value: {value!r}")


def _save(
    fig,
    output: str | Path,
    dpi: int,
    *,
    formats: Sequence[str] | None = None,
) -> list[str]:
    # Keep labels and legends inside the declared physical canvas without
    # changing its dimensions (unlike bbox_inches="tight").
    fig.tight_layout(pad=1.2)
    return [
        str(path)
        for path in finalize_figure(fig, output, formats=formats, dpi=dpi, close=True)
    ]


# ---------------------------------------------------------------------------
# Model / AI performance templates
# ---------------------------------------------------------------------------


def _roc(rows: list[dict[str, str]], output: str | Path, dpi: int):
    _require(rows, ["y_true", "score"])
    y = np.array([_binary(row["y_true"]) for row in rows], dtype=int)
    score = np.array([float(row["score"]) for row in rows], dtype=float)
    if len(np.unique(y)) != 2:
        raise ValueError("ROC requires both negative and positive observations")
    positives = int((y == 1).sum())
    negatives = int((y == 0).sum())
    fpr = [0.0]
    tpr = [0.0]
    for threshold in sorted(np.unique(score), reverse=True):
        predicted = score >= threshold
        tpr.append(float(((y == 1) & predicted).sum() / positives))
        fpr.append(float(((y == 0) & predicted).sum() / negatives))
    auc = float(np.trapezoid(tpr, fpr))
    fig, ax = plt.subplots(figsize=(5.2, 4.6))
    ax.plot(fpr, tpr, label=f"AUROC = {auc:.3f}")
    ax.plot([0, 1], [0, 1], ls="--", lw=1.2, color=PALETTE.get("gray_mid", "#767676"))
    ax.set(xlabel="False positive rate", ylabel="True positive rate", xlim=(0, 1), ylim=(0, 1))
    ax.legend(frameon=False, loc="lower right")
    return fig


def _pr(rows: list[dict[str, str]], output: str | Path, dpi: int):
    _require(rows, ["y_true", "score"])
    y = np.array([_binary(row["y_true"]) for row in rows], dtype=int)
    score = np.array([float(row["score"]) for row in rows], dtype=float)
    positives = int((y == 1).sum())
    if positives == 0:
        raise ValueError("PR requires at least one positive observation")
    recall = [0.0]
    precision = [1.0]
    for threshold in sorted(np.unique(score), reverse=True):
        predicted = score >= threshold
        tp = int(((y == 1) & predicted).sum())
        fp = int(((y == 0) & predicted).sum())
        recall.append(tp / positives)
        precision.append(tp / max(tp + fp, 1))
    auprc = float(np.trapezoid(precision, recall))
    prevalence = positives / len(y)
    fig, ax = plt.subplots(figsize=(5.2, 4.6))
    ax.step(recall, precision, where="post", label=f"AUPRC (trapezoidal) = {auprc:.3f}")
    ax.axhline(
        prevalence,
        ls="--",
        lw=1.2,
        color=PALETTE.get("gray_mid", "#767676"),
        label=f"Prevalence = {prevalence:.3f}",
    )
    ax.set(xlabel="Recall", ylabel="Precision", xlim=(0, 1), ylim=(0, 1))
    ax.legend(frameon=False, loc="lower left")
    return fig


def _calibration(rows: list[dict[str, str]], output: str | Path, dpi: int, bins: int = 10):
    _require(rows, ["y_true", "probability"])
    y = np.array([_binary(row["y_true"]) for row in rows], dtype=float)
    p = np.array([float(row["probability"]) for row in rows], dtype=float)
    if np.any((p < 0) | (p > 1)):
        raise ValueError("probability values must be within [0, 1]")
    edges = np.linspace(0, 1, bins + 1)
    idx = np.minimum(np.digitize(p, edges[1:-1]), bins - 1)
    xs: list[float] = []
    ys: list[float] = []
    for b in range(bins):
        mask = idx == b
        if mask.any():
            xs.append(float(p[mask].mean()))
            ys.append(float(y[mask].mean()))
    fig, ax = plt.subplots(figsize=(5.2, 4.6))
    ax.plot([0, 1], [0, 1], ls="--", lw=1.2, color=PALETTE.get("gray_mid", "#767676"))
    ax.plot(xs, ys, marker="o")
    ax.set(xlabel="Mean predicted probability", ylabel="Observed event fraction", xlim=(0, 1), ylim=(0, 1))
    return fig


def _confusion(rows: list[dict[str, str]], output: str | Path, dpi: int):
    _require(rows, ["y_true", "y_pred"])
    labels = sorted({row["y_true"] for row in rows} | {row["y_pred"] for row in rows})
    pos = {label: i for i, label in enumerate(labels)}
    matrix = np.zeros((len(labels), len(labels)), dtype=int)
    for row in rows:
        matrix[pos[row["y_true"]], pos[row["y_pred"]]] += 1
    fig, ax = plt.subplots(figsize=(5.0, 4.5))
    im = ax.imshow(matrix, cmap="Blues")
    for i in range(len(labels)):
        for j in range(len(labels)):
            ax.text(j, i, str(matrix[i, j]), ha="center", va="center")
    ax.set_xticks(range(len(labels)), labels=labels, rotation=45, ha="right")
    ax.set_yticks(range(len(labels)), labels=labels)
    ax.set(xlabel="Predicted", ylabel="Observed")
    fig.colorbar(im, ax=ax, fraction=0.046, pad=0.04)
    return fig


# ---------------------------------------------------------------------------
# Distributions & experimental biology templates
# ---------------------------------------------------------------------------


def _distribution_box(rows: list[dict[str, str]], output: str | Path, dpi: int, **kwargs: Any):
    _require(rows, ["group", "value"])
    groups = [row["group"] for row in rows]
    values = [row["value"] for row in rows]
    n_groups = len(dict.fromkeys(groups))
    fig, ax = plt.subplots(figsize=(max(5.2, 0.8 * n_groups + 2.6), 4.8))
    make_box_plot(ax, groups, values, ylabel=kwargs.pop("ylabel", "Value"), **kwargs)
    return fig


def _distribution_violin(rows: list[dict[str, str]], output: str | Path, dpi: int, **kwargs: Any):
    _require(rows, ["group", "value"])
    groups = [row["group"] for row in rows]
    values = [row["value"] for row in rows]
    n_groups = len(dict.fromkeys(groups))
    fig, ax = plt.subplots(figsize=(max(5.2, 0.8 * n_groups + 2.6), 4.8))
    make_violin_plot(ax, groups, values, ylabel=kwargs.pop("ylabel", "Value"), **kwargs)
    return fig


def _distribution_histogram(
    rows: list[dict[str, str]],
    output: str | Path,
    dpi: int,
    bins: int = 20,
):
    _require(rows, ["value"])
    groups = list(dict.fromkeys((row.get("group") or "All") for row in rows))
    fig, ax = plt.subplots(figsize=(5.8, 4.8))
    colors = [
        PALETTE["blue_main"],
        PALETTE["red_strong"],
        PALETTE["green_3"],
        PALETTE["teal"],
        PALETTE["violet"],
    ]
    for index, group in enumerate(groups):
        values = [float(row["value"]) for row in rows if (row.get("group") or "All") == group]
        ax.hist(values, bins=bins, histtype="step", linewidth=1.8, color=colors[index % len(colors)], label=str(group))
    ax.set(xlabel="Value", ylabel="Count")
    if len(groups) > 1:
        ax.legend(frameon=False)
    return fig


def _paired(rows: list[dict[str, str]], output: str | Path, dpi: int, state_order=None, **kwargs: Any):
    _require(rows, ["subject", "state", "value"])
    subjects = [row["subject"] for row in rows]
    states = [row["state"] for row in rows]
    values = [row["value"] for row in rows]
    groups = [row["group"] for row in rows] if "group" in rows[0] and any(row.get("group") for row in rows) else None
    fig, ax = plt.subplots(figsize=(6.0, 4.8))
    make_paired_plot(
        ax,
        subjects,
        states,
        values,
        state_order=state_order,
        groups=groups,
        ylabel=kwargs.pop("ylabel", "Value"),
        **kwargs,
    )
    return fig


def _column_scatter(rows: list[dict[str, str]], output: str | Path, dpi: int, **kwargs: Any):
    _require(rows, ["group", "value"])
    n_groups = len(dict.fromkeys(row["group"] for row in rows))
    fig, ax = plt.subplots(figsize=(max(5.2, 0.85 * n_groups + 2.4), 4.8))
    make_column_scatter(ax, rows, ylabel=kwargs.pop("ylabel", "Value"), **kwargs)
    return fig


def _summary_errorbar(rows: list[dict[str, str]], output: str | Path, dpi: int, **kwargs: Any):
    _require(rows, ["group", "value"])
    n_groups = len(dict.fromkeys(row["group"] for row in rows))
    fig, ax = plt.subplots(figsize=(max(5.2, 0.85 * n_groups + 2.4), 4.8))
    make_summary_errorbar(ax, rows, ylabel=kwargs.pop("ylabel", "Value"), **kwargs)
    return fig


def _bar_points(rows: list[dict[str, str]], output: str | Path, dpi: int, **kwargs: Any):
    _require(rows, ["group", "value"])
    n_groups = len(dict.fromkeys(row["group"] for row in rows))
    fig, ax = plt.subplots(figsize=(max(5.2, 0.85 * n_groups + 2.4), 4.8))
    make_bar_with_points(ax, rows, ylabel=kwargs.pop("ylabel", "Value"), **kwargs)
    return fig


def _grouped_scatter(rows: list[dict[str, str]], output: str | Path, dpi: int, **kwargs: Any):
    _require(rows, ["group", "subgroup", "value"])
    n_groups = len(dict.fromkeys(row["group"] for row in rows))
    fig, ax = plt.subplots(figsize=(max(5.8, 1.1 * n_groups + 2.6), 4.8))
    make_grouped_scatter(ax, rows, ylabel=kwargs.pop("ylabel", "Value"), **kwargs)
    return fig


def _superplot(rows: list[dict[str, str]], output: str | Path, dpi: int, **kwargs: Any):
    _require(rows, ["group", "value"])
    n_groups = len(dict.fromkeys(row["group"] for row in rows))
    fig, ax = plt.subplots(figsize=(max(5.6, 0.95 * n_groups + 2.6), 4.8))
    make_superplot(ax, rows, ylabel=kwargs.pop("ylabel", "Value"), **kwargs)
    return fig


def _estimation_plot(rows: list[dict[str, str]], output: str | Path, dpi: int, **kwargs: Any):
    _require(rows, ["group", "value"])
    n_groups = len(dict.fromkeys(row["group"] for row in rows))
    fig = plt.figure(figsize=(6.8, 4.8) if n_groups == 2 else (max(6.2, 1.0 * n_groups + 2.4), 6.2))
    make_estimation_plot(fig, rows, ylabel=kwargs.pop("ylabel", "Value"), **kwargs)
    return fig


def _xy_kinetics(rows: list[dict[str, str]], output: str | Path, dpi: int, **kwargs: Any):
    fig, ax = plt.subplots(figsize=(6.2, 4.8))
    make_xy_kinetics(
        ax,
        rows,
        xlabel=kwargs.pop("xlabel", "Time"),
        ylabel=kwargs.pop("ylabel", "Response"),
        **kwargs,
    )
    return fig


def _dose_response(rows: list[dict[str, str]], output: str | Path, dpi: int, **kwargs: Any):
    stats = kwargs.pop("stats", None)
    if stats is not None and "fit_result" not in kwargs:
        kwargs["fit_result"] = stats
    fig, ax = plt.subplots(figsize=(6.2, 4.8))
    make_dose_response(ax, rows, **kwargs)
    return fig


# ---------------------------------------------------------------------------
# Clinical & oncology templates
# ---------------------------------------------------------------------------


def _timeline(rows: list[dict[str, str]], output: str | Path, dpi: int):
    _require(rows, ["row", "start", "end", "label"])
    row_names = list(dict.fromkeys(row["row"] for row in rows))
    ymap = {name: i for i, name in enumerate(row_names)}
    fig, ax = plt.subplots(figsize=(8.0, max(3.0, 0.45 * len(row_names) + 1.5)))
    for item in rows:
        start = float(item["start"])
        end = float(item["end"])
        y = ymap[item["row"]]
        ax.barh(
            y,
            end - start,
            left=start,
            height=0.55,
            color=PALETTE.get("blue_secondary", "#3775BA"),
            edgecolor="black",
            linewidth=0.6,
        )
        if item["label"]:
            ax.text((start + end) / 2, y, item["label"], ha="center", va="center", fontsize=8)
    ax.set_yticks(range(len(row_names)), labels=row_names)
    ax.invert_yaxis()
    ax.set_xlabel("Time")
    return fig


def _km(rows: list[dict[str, str]], output: str | Path, dpi: int, **kwargs: Any):
    _require(rows, ["duration", "event"])
    show_rt = bool(kwargs.get("risk_table") or kwargs.get("show_risk_table"))
    if show_rt:
        fig = plt.figure(figsize=(6.8, 5.8))
        make_kaplan_meier(fig, rows, **kwargs)
    else:
        fig, ax = plt.subplots(figsize=(5.8, 4.8))
        make_kaplan_meier(ax, rows, **kwargs)
    return fig


def _forest(rows: list[dict[str, str]], output: str | Path, dpi: int, null: float = 1.0, **kwargs: Any):
    _require(rows, ["label", "estimate", "lower", "upper"])
    labels = [row["label"] for row in rows]
    estimate = np.array([float(row["estimate"]) for row in rows])
    lower = np.array([float(row["lower"]) for row in rows])
    upper = np.array([float(row["upper"]) for row in rows])
    p_values = (
        [float(row["p"]) if row.get("p") not in (None, "") else None for row in rows]
        if "p" in rows[0]
        else (
            [float(row["pvalue"]) if row.get("pvalue") not in (None, "") else None for row in rows]
            if "pvalue" in rows[0]
            else None
        )
    )
    n_values = (
        [int(float(row["n"])) if row.get("n") not in (None, "") else None for row in rows]
        if "n" in rows[0]
        else None
    )
    fig, ax = plt.subplots(figsize=(max(6.2, 7.0 if kwargs.get("show_table") else 6.2), max(3.5, 0.45 * len(rows) + 1.5)))
    make_forest_plot(
        ax,
        labels,
        estimate,
        lower,
        upper,
        null_value=kwargs.pop("null_value", null),
        p_values=kwargs.pop("p_values", p_values),
        n_values=kwargs.pop("n_values", n_values),
        xlabel=kwargs.pop("xlabel", "Effect estimate"),
        **kwargs,
    )
    return fig


def _bland_altman(rows: list[dict[str, str]], output: str | Path, dpi: int, **kwargs: Any):
    fig, ax = plt.subplots(figsize=(6.2, 4.8))
    make_bland_altman(ax, rows, **kwargs)
    return fig


def _waterfall(rows: list[dict[str, str]], output: str | Path, dpi: int, **kwargs: Any):
    fig, ax = plt.subplots(figsize=(max(6.4, 0.3 * len(rows) + 2.5), 4.6))
    make_waterfall_plot(ax, rows, **kwargs)
    return fig


def _swimmer(rows: list[dict[str, str]], output: str | Path, dpi: int, **kwargs: Any):
    n_pat = len(dict.fromkeys(row.get("patient") or row.get("subject") or row.get("id") or str(i) for i, row in enumerate(rows)))
    fig, ax = plt.subplots(figsize=(7.6, max(3.6, 0.42 * n_pat + 1.6)))
    make_swimmer_plot(ax, rows, **kwargs)
    return fig


def _spider(rows: list[dict[str, str]], output: str | Path, dpi: int, **kwargs: Any):
    fig, ax = plt.subplots(figsize=(6.4, 4.8))
    make_spider_plot(ax, rows, **kwargs)
    return fig


def _proportions(rows: list[dict[str, str]], output: str | Path, dpi: int, **kwargs: Any):
    n_grp = len(dict.fromkeys(row.get("group") or str(i) for i, row in enumerate(rows)))
    fig, ax = plt.subplots(figsize=(max(5.4, 0.9 * n_grp + 2.4), 4.8))
    make_proportions_plot(ax, rows, **kwargs)
    return fig


# ---------------------------------------------------------------------------
# Genetics & genomics templates
# ---------------------------------------------------------------------------


def _cnv(rows: list[dict[str, str]], output: str | Path, dpi: int):
    _require(rows, ["chromosome", "start", "end", "value"])
    chromosomes = list(dict.fromkeys(row["chromosome"] for row in rows))
    offsets: dict[str, float] = {}
    cursor = 0.0
    for chromosome in chromosomes:
        max_end = max(float(row["end"]) for row in rows if row["chromosome"] == chromosome)
        offsets[chromosome] = cursor
        cursor += max_end
    fig, ax = plt.subplots(figsize=(9.0, 4.5))
    centers: list[float] = []
    for i, chromosome in enumerate(chromosomes):
        subset = [row for row in rows if row["chromosome"] == chromosome]
        max_end = max(float(row["end"]) for row in subset)
        centers.append(offsets[chromosome] + max_end / 2)
        color = PALETTE["blue_main"] if i % 2 == 0 else PALETTE.get("blue_secondary", "#3775BA")
        for row in subset:
            ax.plot(
                [offsets[chromosome] + float(row["start"]), offsets[chromosome] + float(row["end"])],
                [float(row["value"])] * 2,
                color=color,
                lw=2.0,
            )
    ax.set_xticks(centers, labels=chromosomes, rotation=45, ha="right")
    ax.set_ylabel("Copy-number signal")
    ax.axhline(0, color=PALETTE.get("gray_mid", "#767676"), lw=1)
    return fig


def _lollipop(rows: list[dict[str, str]], output: str | Path, dpi: int):
    _require(rows, ["position", "label"])
    positions = np.array([float(row["position"]) for row in rows])
    values = np.array([float(row.get("value") or 1.0) for row in rows])
    fig, ax = plt.subplots(figsize=(8.0, 3.8))
    ax.axhline(0, color=PALETTE.get("gray_dark", "#4D4D4D"), lw=2)
    for x, height, row in zip(positions, values, rows):
        ax.vlines(x, 0, height, color=PALETTE["blue_main"], lw=1.5)
        ax.scatter([x], [height], s=45, color=PALETTE["blue_main"], edgecolor="black", linewidth=0.5)
        ax.text(x, height, row["label"], rotation=45, ha="left", va="bottom", fontsize=8)
    ax.set(xlabel="Protein position", ylabel="Count / weight")
    ax.set_ylim(bottom=min(-0.05, ax.get_ylim()[0]))
    return fig


def _signature(rows: list[dict[str, str]], output: str | Path, dpi: int):
    _require(rows, ["sample", "signature", "exposure"])
    samples = list(dict.fromkeys(row["sample"] for row in rows))
    signatures = list(dict.fromkeys(row["signature"] for row in rows))
    matrix = np.zeros((len(signatures), len(samples)))
    sample_index = {sample: i for i, sample in enumerate(samples)}
    signature_index = {signature: i for i, signature in enumerate(signatures)}
    for row in rows:
        matrix[signature_index[row["signature"]], sample_index[row["sample"]]] += float(row["exposure"])
    fig, ax = plt.subplots(figsize=(8.0, 5.0))
    bottom = np.zeros(len(samples))
    cmap = plt.get_cmap("tab20")
    for i, signature in enumerate(signatures):
        ax.bar(np.arange(len(samples)), matrix[i], bottom=bottom, label=signature, color=cmap(i % 20), width=0.85)
        bottom += matrix[i]
    ax.set_xticks(range(len(samples)), labels=samples, rotation=90)
    ax.set_ylabel("Exposure")
    ax.legend(frameon=False, bbox_to_anchor=(1.02, 1), loc="upper left")
    return fig


def _volcano(rows: list[dict[str, str]], output: str | Path, dpi: int, **kwargs: Any):
    fig, ax = plt.subplots(figsize=(6.4, 5.2))
    make_volcano_plot(ax, rows, **kwargs)
    return fig


def _ma_plot(rows: list[dict[str, str]], output: str | Path, dpi: int, **kwargs: Any):
    fig, ax = plt.subplots(figsize=(6.4, 4.8))
    make_ma_plot(ax, rows, **kwargs)
    return fig


def _manhattan(rows: list[dict[str, str]], output: str | Path, dpi: int, **kwargs: Any):
    fig, ax = plt.subplots(figsize=(9.2, 4.4))
    make_manhattan_plot(ax, rows, **kwargs)
    return fig


def _qq_plot(rows: list[dict[str, str]], output: str | Path, dpi: int, **kwargs: Any):
    fig, ax = plt.subplots(figsize=(5.2, 5.0))
    make_qq_plot(ax, rows, **kwargs)
    return fig


def _pca_variance(rows: list[dict[str, str]], output: str | Path, dpi: int, **kwargs: Any):
    show_scree = bool(kwargs.get("show_scree", False))
    if show_scree:
        fig = plt.figure(figsize=(8.4, 4.6))
        make_pca_plot(fig, rows, **kwargs)
    else:
        fig, ax = plt.subplots(figsize=(6.0, 5.0))
        make_pca_plot(ax, rows, **kwargs)
    return fig


def _mutational_spectrum(rows: list[dict[str, str]], output: str | Path, dpi: int, **kwargs: Any):
    fig, ax = plt.subplots(figsize=(10.5, 4.2))
    make_mutational_spectrum(ax, rows, **kwargs)
    return fig


def _enrichment_dotplot(rows: list[dict[str, str]], output: str | Path, dpi: int, **kwargs: Any):
    top_n = int(kwargs.get("top_n", 20))
    n_rows = min(len(rows), top_n)
    fig, ax = plt.subplots(figsize=(8.6, max(4.4, 0.36 * n_rows + 1.8)))
    make_enrichment_dotplot(ax, rows, **kwargs)
    return fig


_RENDERERS = {
    "roc": _roc,
    "pr": _pr,
    "calibration": _calibration,
    "confusion-matrix": _confusion,
    "distribution-box": _distribution_box,
    "distribution-violin": _distribution_violin,
    "distribution-histogram": _distribution_histogram,
    "paired-change": _paired,
    "column-scatter": _column_scatter,
    "summary-errorbar": _summary_errorbar,
    "bar-points": _bar_points,
    "grouped-scatter": _grouped_scatter,
    "superplot": _superplot,
    "estimation-plot": _estimation_plot,
    "xy-kinetics": _xy_kinetics,
    "dose-response": _dose_response,
    "patient-timeline": _timeline,
    "kaplan-meier": _km,
    "forest-simple": _forest,
    "bland-altman": _bland_altman,
    "waterfall": _waterfall,
    "swimmer": _swimmer,
    "spider-trajectory": _spider,
    "proportions-ci": _proportions,
    "cnv-profile": _cnv,
    "variant-lollipop": _lollipop,
    "signature-exposure": _signature,
    "volcano": _volcano,
    "ma-plot": _ma_plot,
    "manhattan": _manhattan,
    "qq-plot": _qq_plot,
    "pca-variance": _pca_variance,
    "mutational-spectrum": _mutational_spectrum,
    "enrichment-dotplot": _enrichment_dotplot,
}


_GROUP_D_TEMPLATES: frozenset[str] = frozenset(
    {
        "volcano",
        "ma-plot",
        "manhattan",
        "qq-plot",
        "pca-variance",
        "mutational-spectrum",
        "enrichment-dotplot",
    }
)

_STATS_TEMPLATES: frozenset[str] = frozenset(
    {
        "distribution-box",
        "distribution-violin",
        "paired-change",
        "column-scatter",
        "summary-errorbar",
        "bar-points",
        "grouped-scatter",
        "superplot",
        "dose-response",
        "kaplan-meier",
        "bland-altman",
        "proportions-ci",
    }
)

_BRACKET_TEMPLATES: frozenset[str] = frozenset(
    {
        "distribution-box",
        "distribution-violin",
        "paired-change",
        "column-scatter",
        "summary-errorbar",
        "bar-points",
        "grouped-scatter",
        "superplot",
    }
)

_ERROR_BAR_TEMPLATES: frozenset[str] = frozenset(
    {
        "column-scatter",
        "summary-errorbar",
        "bar-points",
        "paired-change",
        "grouped-scatter",
        "superplot",
        "xy-kinetics",
        "dose-response",
    }
)

_MAPPING_COLOR_TEMPLATES: frozenset[str] = frozenset(
    {
        "kaplan-meier",
        "waterfall",
        "swimmer",
        "spider-trajectory",
        "proportions-ci",
    }
)

_SEQUENCE_COLOR_TEMPLATES: frozenset[str] = frozenset(
    {
        "distribution-box",
        "distribution-violin",
        "paired-change",
        "column-scatter",
        "summary-errorbar",
        "bar-points",
        "grouped-scatter",
        "estimation-plot",
        "xy-kinetics",
        "dose-response",
        "forest-simple",
        "manhattan",
        "pca-variance",
    }
)

_SBS96_CLASSES: frozenset[str] = frozenset({"C>A", "C>G", "C>T", "T>A", "T>C", "T>G"})


def _apply_style(domain_profile: str | None) -> None:
    if domain_profile is None:
        apply_publication_style()
        return
    sig = inspect.signature(apply_publication_style)
    accepts_domain = "domain_profile" in sig.parameters or any(
        param.kind is inspect.Parameter.VAR_KEYWORD
        for param in sig.parameters.values()
    )
    if accepts_domain:
        apply_publication_style(domain_profile=domain_profile)
    else:
        apply_publication_style()


def _observed_row_tokens(
    template_id: str,
    rows: list[dict[str, str]],
    kwargs: Mapping[str, Any],
) -> list[str]:
    if template_id == "superplot":
        if kwargs.get("replicate_order"):
            return [str(v) for v in kwargs["replicate_order"]]
        candidates = ("replicate", "bio_rep", "biological_replicate", "rep", "experiment", "donor", "batch")
    elif template_id == "grouped-scatter":
        if kwargs.get("subgroup_order"):
            return [str(v) for v in kwargs["subgroup_order"]]
        candidates = ("subgroup", "hue", "treatment", "subcondition", "arm", "series")
    else:
        if kwargs.get("group_order"):
            return [str(v) for v in kwargs["group_order"]]
        if template_id == "waterfall":
            candidates = ("response", "group", "arm", "subgroup")
        else:
            candidates = ("group", "arm", "cohort", "condition", "treatment", "series", "cluster", "category")
    first = rows[0]
    for col in candidates:
        if col in first and any(str(row.get(col) or "").strip() for row in rows):
            return list(
                dict.fromkeys(
                    str(row[col]).strip()
                    for row in rows
                    if str(row.get(col) or "").strip()
                )
            )
    return []


def _apply_semantic_palette(
    template_id: str,
    rows: list[dict[str, str]],
    semantic: Mapping[str, str],
    kwargs: dict[str, Any],
) -> None:
    sem_dict = {str(k): str(v) for k, v in semantic.items()}
    sem_list = list(sem_dict.values())
    if not sem_list:
        return

    observed = _observed_row_tokens(template_id, rows, kwargs)
    any_match = any(tok in sem_dict for tok in observed)

    if template_id == "superplot":
        if "replicate_colors" not in kwargs and "colors" not in kwargs:
            if any_match:
                kwargs["replicate_colors"] = [
                    sem_dict.get(tok, sem_list[idx % len(sem_list)])
                    for idx, tok in enumerate(observed)
                ]
            else:
                kwargs["replicate_colors"] = sem_list
        return

    if template_id in {"bland-altman", "qq-plot"}:
        if "color" not in kwargs and "colors" not in kwargs:
            kwargs["color"] = sem_list[0]
        return

    if template_id in {"volcano", "ma-plot"}:
        if "colors" not in kwargs:
            matched = {k: sem_dict[k] for k in ("up", "down", "ns") if k in sem_dict}
            if matched:
                kwargs["colors"] = matched
        return

    if template_id == "mutational-spectrum":
        if "class_colors" not in kwargs:
            matched = {k: sem_dict[k] for k in _SBS96_CLASSES if k in sem_dict}
            if matched:
                kwargs["class_colors"] = matched
        return

    if template_id in _MAPPING_COLOR_TEMPLATES:
        if "colors" not in kwargs:
            kwargs["colors"] = dict(sem_dict) if any_match else sem_list
        return

    if template_id in _SEQUENCE_COLOR_TEMPLATES:
        if "colors" not in kwargs:
            if any_match:
                kwargs["colors"] = [
                    sem_dict.get(tok, sem_list[idx % len(sem_list)])
                    for idx, tok in enumerate(observed)
                ]
            else:
                kwargs["colors"] = sem_list


def _normalize_caller_colors(
    template_id: str,
    rows: list[dict[str, str]],
    kwargs: dict[str, Any],
) -> None:
    if "colors" not in kwargs:
        return
    raw_colors = kwargs["colors"]
    if template_id == "superplot":
        kwargs.pop("colors", None)
        if "replicate_colors" not in kwargs and raw_colors is not None:
            kwargs["replicate_colors"] = (
                list(raw_colors.values()) if isinstance(raw_colors, Mapping) else raw_colors
            )
    elif template_id in {"bland-altman", "qq-plot"}:
        kwargs.pop("colors", None)
        if "color" not in kwargs and raw_colors:
            if isinstance(raw_colors, Mapping):
                kwargs["color"] = str(next(iter(raw_colors.values())))
            elif not isinstance(raw_colors, (str, bytes)):
                kwargs["color"] = str(list(raw_colors)[0])
            else:
                kwargs["color"] = str(raw_colors)
    elif template_id in {"enrichment-dotplot", "mutational-spectrum"}:
        kwargs.pop("colors", None)
    elif template_id in _SEQUENCE_COLOR_TEMPLATES and isinstance(raw_colors, Mapping):
        observed = _observed_row_tokens(template_id, rows, kwargs)
        fallback = list(raw_colors.values())
        if observed and fallback:
            kwargs["colors"] = [
                str(raw_colors.get(tok, fallback[idx % len(fallback)]))
                for idx, tok in enumerate(observed)
            ]
        elif fallback:
            kwargs["colors"] = [str(v) for v in fallback]


def render_template(
    template_id: str,
    data: str | Path,
    output: str | Path,
    *,
    delimiter: str = "\t",
    dpi: int = 300,
    options: dict[str, Any] | None = None,
) -> list[str]:
    if template_id not in _RENDERERS:
        raise KeyError(f"no core Matplotlib renderer for template {template_id!r}")
    kwargs = dict(options or {})
    kwargs.pop("template_id", None)
    opt_delimiter = kwargs.pop("delimiter", None)
    palette_path = kwargs.pop("palette_path", None)
    formats = kwargs.pop("formats", None)
    title = kwargs.pop("title", None)
    columns = kwargs.pop("columns", None)
    col_map_alt = kwargs.pop("column_map", None)
    if columns is None:
        columns = col_map_alt
    font_size = kwargs.pop("font_size", None)
    axes_linewidth = kwargs.pop("axes_linewidth", None)
    line_width = kwargs.pop("line_width", None)
    domain_profile = kwargs.pop("domain_profile", None)
    stats = kwargs.pop("stats", None)
    annotation_style = kwargs.pop("annotation_style", None)
    domain_context = kwargs.pop("domain_context", None)

    for axis_key in ("xlabel", "ylabel"):
        if axis_key in kwargs and kwargs[axis_key] is None:
            kwargs.pop(axis_key)

    _apply_style(domain_profile)

    effective_delimiter = delimiter
    if delimiter == "\t" and opt_delimiter is not None:
        raw_delim = str(opt_delimiter)
        if raw_delim in {"\\t", "tab"}:
            effective_delimiter = "\t"
        elif raw_delim == "comma":
            effective_delimiter = ","
        else:
            effective_delimiter = raw_delim

    rows = _read_rows(data, delimiter=effective_delimiter)

    if columns is not None:
        if not isinstance(columns, Mapping):
            raise TypeError("columns must be a mapping of canonical_col -> source_col")
        if columns:
            available_cols = list(rows[0].keys())
            missing_src = [
                f"{canonical}={user_col!r}"
                for canonical, user_col in columns.items()
                if str(user_col) not in rows[0]
            ]
            if missing_src:
                raise ValueError(
                    f"mapped source column(s) not found in table: {', '.join(missing_src)} "
                    f"(available columns: {available_cols})"
                )
            rows = [
                {
                    **row,
                    **{str(canonical): row[str(user_col)] for canonical, user_col in columns.items()},
                }
                for row in rows
            ]
            if "ylabel" not in kwargs:
                for key in ("value", "y", "response", "change"):
                    if key in columns and columns[key]:
                        kwargs["ylabel"] = str(columns[key])
                        break
            if "xlabel" not in kwargs:
                for key in ("x", "dose", "duration", "time"):
                    if key in columns and columns[key]:
                        kwargs["xlabel"] = str(columns[key])
                        break

    if palette_path is not None and str(palette_path).strip():
        pal_file = Path(str(palette_path))
        if pal_file.is_file():
            pal_payload = load_paper_palette(pal_file)
            semantic = pal_payload.get("semantic") or {}
            if semantic:
                _apply_semantic_palette(template_id, rows, semantic, kwargs)

    _normalize_caller_colors(template_id, rows, kwargs)

    if template_id not in _ERROR_BAR_TEMPLATES:
        kwargs.pop("error_bar", None)
        kwargs.pop("error_type", None)
    elif kwargs.get("error_bar") == "none":
        kwargs.pop("error_bar", None)
        if template_id in {"column-scatter", "grouped-scatter"} and "summary" not in kwargs:
            kwargs["summary"] = None
    elif template_id == "paired-change" and (
        kwargs.get("error_bar") is not None
        or kwargs.get("error_type") is not None
        or kwargs.get("error") is not None
    ):
        kwargs.setdefault("show_summary", True)

    ann_norm = str(annotation_style).strip().casefold() if annotation_style is not None else None
    suppress_brackets = ann_norm == "none"

    if stats is not None and stats != "" and template_id in _STATS_TEMPLATES:
        if not (suppress_brackets and (template_id in _BRACKET_TEMPLATES or template_id == "proportions-ci")):
            kwargs["stats"] = stats

    if annotation_style is not None:
        if ann_norm == "none":
            if template_id == "kaplan-meier":
                kwargs.setdefault("show_p", False)
        elif template_id in {"kaplan-meier", "proportions-ci"}:
            kwargs.setdefault("p_style", annotation_style)
        elif template_id in _BRACKET_TEMPLATES:
            bkw = dict(kwargs.get("bracket_kwargs") or {})
            bkw.setdefault("style", annotation_style)
            kwargs["bracket_kwargs"] = bkw

    if domain_context is not None:
        if template_id in {"proportions-ci", "forest-simple"}:
            kwargs.setdefault("domain_context", domain_context)
        elif template_id in _BRACKET_TEMPLATES and not suppress_brackets:
            bkw = dict(kwargs.get("bracket_kwargs") or {})
            bkw.setdefault("domain_context", domain_context)
            kwargs["bracket_kwargs"] = bkw

    post_title: str | None = None
    if title is not None:
        if template_id in _GROUP_D_TEMPLATES:
            kwargs["title"] = str(title)
        else:
            post_title = str(title)

    renderer = _RENDERERS[template_id]
    sig = inspect.signature(renderer)
    accepts_var_kw = any(
        param.kind is inspect.Parameter.VAR_KEYWORD
        for param in sig.parameters.values()
    )
    post_xlabel: str | None = None
    post_ylabel: str | None = None
    if not accepts_var_kw:
        raw_xl = kwargs.pop("xlabel", None)
        raw_yl = kwargs.pop("ylabel", None)
        post_xlabel = str(raw_xl) if raw_xl is not None else None
        post_ylabel = str(raw_yl) if raw_yl is not None else None
        kwargs = {
            k: v
            for k, v in kwargs.items()
            if k in sig.parameters and k not in {"rows", "output", "dpi"}
        }
    elif template_id == "forest-simple":
        raw_yl = kwargs.pop("ylabel", None)
        post_ylabel = str(raw_yl) if raw_yl is not None else None

    rc_overrides: dict[str, Any] = {}
    if font_size is not None:
        fs = float(font_size)
        rc_overrides["font.size"] = fs
        if axes_linewidth is None and fs <= 13.0:
            rc_overrides["axes.linewidth"] = 1.0
        if line_width is None and fs <= 13.0:
            rc_overrides["lines.linewidth"] = 1.6
    if axes_linewidth is not None:
        rc_overrides["axes.linewidth"] = float(axes_linewidth)
    if line_width is not None:
        rc_overrides["lines.linewidth"] = float(line_width)

    ctx = mpl.rc_context(rc_overrides) if rc_overrides else contextlib.nullcontext()
    with ctx:
        fig = renderer(rows, output, dpi, **kwargs)
        if getattr(fig, "axes", None):
            if post_xlabel is not None:
                fig.axes[0].set_xlabel(post_xlabel)
            if post_ylabel is not None:
                fig.axes[0].set_ylabel(post_ylabel)
            if post_title is not None:
                fig.axes[0].set_title(post_title)
        save_params = inspect.signature(_save).parameters
        supports_formats = "formats" in save_params or any(
            param.kind is inspect.Parameter.VAR_KEYWORD
            for param in save_params.values()
        )
        if formats is not None and supports_formats:
            return _save(fig, output, dpi, formats=formats)
        return _save(fig, output, dpi)
