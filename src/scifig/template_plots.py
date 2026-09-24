"""Core Matplotlib renderers for reusable clinical/genetic/model templates."""

from __future__ import annotations

import csv
from collections import defaultdict
from pathlib import Path
from typing import Any

import matplotlib.pyplot as plt
import numpy as np

from .export import finalize_figure
from .style import PALETTE, apply_publication_style


def _read_rows(path: str | Path, delimiter: str = "\t") -> list[dict[str, str]]:
    with Path(path).open("r", encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle, delimiter=delimiter))
    if not rows:
        raise ValueError("template input table is empty")
    return rows


def _require(rows: list[dict[str, str]], columns: list[str]) -> None:
    missing = [col for col in columns if col not in rows[0]]
    if missing:
        raise ValueError("missing required column(s): " + ", ".join(missing))


def _binary(value: str) -> int:
    token = str(value).strip().casefold()
    if token in {"1", "true", "yes", "event", "positive", "pos"}:
        return 1
    if token in {"0", "false", "no", "censored", "negative", "neg"}:
        return 0
    raise ValueError(f"cannot interpret binary value: {value!r}")


def _save(fig, output: str | Path, dpi: int) -> list[str]:
    # Keep labels and legends inside the declared physical canvas without
    # changing its dimensions (unlike bbox_inches="tight").
    fig.tight_layout(pad=1.2)
    return [str(path) for path in finalize_figure(fig, output, dpi=dpi, close=True)]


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
    ax.axhline(prevalence, ls="--", lw=1.2, color=PALETTE.get("gray_mid", "#767676"), label=f"Prevalence = {prevalence:.3f}")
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


def _distribution_box(rows: list[dict[str, str]], output: str | Path, dpi: int):
    _require(rows, ["group", "value"])
    groups = list(dict.fromkeys(row["group"] for row in rows))
    values = [[float(row["value"]) for row in rows if row["group"] == group] for group in groups]
    fig, ax = plt.subplots(figsize=(max(5.2, 0.8 * len(groups) + 2.6), 4.8))
    box = ax.boxplot(values, patch_artist=True, showfliers=False)
    ax.set_xticks(range(1, len(groups) + 1), labels=groups)
    for patch in box["boxes"]:
        patch.set(facecolor="white", edgecolor=PALETTE["blue_main"], linewidth=1.5)
    for key in ("whiskers", "caps", "medians"):
        for artist in box[key]:
            artist.set(color=PALETTE["blue_main"], linewidth=1.4)
    for index, group_values in enumerate(values, start=1):
        if not group_values:
            continue
        offsets = np.linspace(-0.08, 0.08, len(group_values)) if len(group_values) > 1 else np.array([0.0])
        ax.scatter(index + offsets, group_values, s=24, alpha=0.6, color=PALETTE["blue_secondary"], zorder=3)
    ax.set_ylabel("Value")
    return fig


def _distribution_violin(rows: list[dict[str, str]], output: str | Path, dpi: int):
    _require(rows, ["group", "value"])
    groups = list(dict.fromkeys(row["group"] for row in rows))
    values = [[float(row["value"]) for row in rows if row["group"] == group] for group in groups]
    if any(len(group_values) < 2 for group_values in values):
        raise ValueError("violin distribution requires at least two observations per group")
    fig, ax = plt.subplots(figsize=(max(5.2, 0.8 * len(groups) + 2.6), 4.8))
    violin = ax.violinplot(values, showmeans=False, showmedians=True, showextrema=True)
    for body in violin["bodies"]:
        body.set_facecolor(PALETTE["blue_secondary"])
        body.set_edgecolor(PALETTE["blue_main"])
        body.set_alpha(0.45)
    for key in ("cmedians", "cbars", "cmins", "cmaxes"):
        if key in violin:
            violin[key].set_color(PALETTE["blue_main"])
            violin[key].set_linewidth(1.2)
    ax.set_xticks(range(1, len(groups) + 1), labels=groups)
    ax.set_ylabel("Value")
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


def _paired(rows: list[dict[str, str]], output: str | Path, dpi: int, state_order=None):
    _require(rows, ["subject", "state", "value"])
    states = state_order or list(dict.fromkeys(row["state"] for row in rows))
    state_idx = {state: i for i, state in enumerate(states)}
    by_subject = defaultdict(list)
    for row in rows:
        if row["state"] in state_idx:
            by_subject[row["subject"]].append((state_idx[row["state"]], float(row["value"])))
    fig, ax = plt.subplots(figsize=(6.0, 4.8))
    for points in by_subject.values():
        points = sorted(points)
        ax.plot([p[0] for p in points], [p[1] for p in points], marker="o", alpha=0.55, color=PALETTE["blue_main"])
    ax.set_xticks(range(len(states)), labels=states)
    ax.set_ylabel("Value")
    return fig


def _timeline(rows: list[dict[str, str]], output: str | Path, dpi: int):
    _require(rows, ["row", "start", "end", "label"])
    row_names = list(dict.fromkeys(row["row"] for row in rows))
    ymap = {name: i for i, name in enumerate(row_names)}
    fig, ax = plt.subplots(figsize=(8.0, max(3.0, 0.45 * len(row_names) + 1.5)))
    for item in rows:
        start = float(item["start"])
        end = float(item["end"])
        y = ymap[item["row"]]
        ax.barh(y, end - start, left=start, height=0.55, color=PALETTE.get("blue_secondary", "#3775BA"), edgecolor="black", linewidth=0.6)
        if item["label"]:
            ax.text((start + end) / 2, y, item["label"], ha="center", va="center", fontsize=8)
    ax.set_yticks(range(len(row_names)), labels=row_names)
    ax.invert_yaxis()
    ax.set_xlabel("Time")
    return fig


def _km(rows: list[dict[str, str]], output: str | Path, dpi: int):
    _require(rows, ["duration", "event"])
    groups = list(dict.fromkeys(row.get("group") or "All" for row in rows))
    fig, ax = plt.subplots(figsize=(5.5, 4.8))
    for group in groups:
        obs = [(float(row["duration"]), _binary(row["event"])) for row in rows if (row.get("group") or "All") == group]
        times = sorted({time for time, event in obs if event == 1})
        survival = 1.0
        xs = [0.0]
        ys = [1.0]
        for time in times:
            n_risk = sum(1 for duration, _ in obs if duration >= time)
            n_events = sum(1 for duration, event in obs if duration == time and event == 1)
            if n_risk:
                next_survival = survival * (1 - n_events / n_risk)
                xs.extend([time, time])
                ys.extend([survival, next_survival])
                survival = next_survival
        if obs:
            xs.append(max(duration for duration, _ in obs))
            ys.append(survival)
        ax.step(xs, ys, where="post", label=str(group))
    ax.set(xlabel="Time", ylabel="Survival probability", ylim=(0, 1.02))
    if len(groups) > 1:
        ax.legend(frameon=False)
    return fig


def _forest(rows: list[dict[str, str]], output: str | Path, dpi: int, null: float = 1.0):
    _require(rows, ["label", "estimate", "lower", "upper"])
    labels = [row["label"] for row in rows]
    estimate = np.array([float(row["estimate"]) for row in rows])
    lower = np.array([float(row["lower"]) for row in rows])
    upper = np.array([float(row["upper"]) for row in rows])
    y = np.arange(len(rows))[::-1]
    fig, ax = plt.subplots(figsize=(6.2, max(3.5, 0.42 * len(rows) + 1.5)))
    ax.errorbar(estimate, y, xerr=np.vstack([estimate - lower, upper - estimate]), fmt="o", capsize=3, color=PALETTE["blue_main"])
    ax.axvline(null, ls="--", lw=1.2, color=PALETTE.get("gray_mid", "#767676"))
    ax.set_yticks(y, labels=labels)
    ax.set_xlabel("Effect estimate")
    return fig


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
            ax.plot([offsets[chromosome] + float(row["start"]), offsets[chromosome] + float(row["end"])], [float(row["value"])] * 2, color=color, lw=2.0)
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


_RENDERERS = {
    "roc": _roc,
    "pr": _pr,
    "calibration": _calibration,
    "confusion-matrix": _confusion,
    "distribution-box": _distribution_box,
    "distribution-violin": _distribution_violin,
    "distribution-histogram": _distribution_histogram,
    "paired-change": _paired,
    "patient-timeline": _timeline,
    "kaplan-meier": _km,
    "forest-simple": _forest,
    "cnv-profile": _cnv,
    "variant-lollipop": _lollipop,
    "signature-exposure": _signature,
}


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
    apply_publication_style()
    rows = _read_rows(data, delimiter=delimiter)
    kwargs = dict(options or {})
    kwargs.pop("template_id", None)
    kwargs.pop("delimiter", None)
    fig = _RENDERERS[template_id](rows, output, dpi, **kwargs)
    return _save(fig, output, dpi)
