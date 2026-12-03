"""Composable genetics and genomics plotting primitives (Features #41-#46).

Clean-room implementation built strictly on Matplotlib ``Axes`` and
``subdivide_axes`` without importing ``matplotlib.pyplot`` so every primitive
composes safely inside Fignimble ``def draw(fig):`` panels and standalone
figures alike.

Numerical hygiene invariants enforced across all primitives:
- ``NA`` / missing entries are excluded and explicitly reported (never coerced
  to ``0`` or ``1``).
- Exact ``p == 0`` / ``padj == 0`` values are explicitly capped to a finite
  documented floor and visually distinguished (never producing ``inf``).
- Dense GWAS scatter clouds (``> rasterize_threshold`` points) are rasterized
  at the ``PathCollection`` level while axes, text, and threshold lines remain
  editable vector artists.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from typing import Any

import numpy as np
from matplotlib.axes import Axes
from matplotlib.colors import Normalize
from matplotlib.lines import Line2D
from matplotlib.patches import Ellipse, Rectangle
from matplotlib.transforms import blended_transform_factory

from ..style import PALETTE
from .core import AxesTarget, _resolve_colors, subdivide_axes

# ---------------------------------------------------------------------------
# Public constants & canonical definitions
# ---------------------------------------------------------------------------

DE_PRESETS: dict[str, dict[str, Any]] = {
    "deseq2": {
        "lfc_col": "log2FoldChange",
        "p_col": "padj",
        "expr_col": "baseMean",
        "log_expr": True,
    },
    "edger": {
        "lfc_col": "logFC",
        "p_col": "FDR",
        "expr_col": "logCPM",
        "log_expr": False,
    },
    "limma": {
        "lfc_col": "logFC",
        "p_col": "adj.P.Val",
        "expr_col": "AveExpr",
        "log_expr": False,
    },
}

SBS96_CLASSES: tuple[str, ...] = ("C>A", "C>G", "C>T", "T>A", "T>C", "T>G")
SBS96_BASES: tuple[str, ...] = ("A", "C", "G", "T")
SBS96_CHANNELS: tuple[str, ...] = tuple(
    f"{left}[{sub}]{right}"
    for sub in SBS96_CLASSES
    for left in SBS96_BASES
    for right in SBS96_BASES
)
_SBS96_CHANNEL_SET: frozenset[str] = frozenset(SBS96_CHANNELS)

SBS96_CLASS_COLORS: dict[str, str] = {
    "C>A": "#1EBFF0",
    "C>G": "#1D1F21",
    "C>T": "#E62725",
    "T>A": "#999999",
    "T>C": "#7FB84E",
    "T>G": "#E38B96",
}

_NA_TOKENS: frozenset[str] = frozenset({"", "na", "nan", "null", "none", "."})

_CHI2_DF1_MEDIAN: float = 0.454936423119572


# ---------------------------------------------------------------------------
# Internal input parsing, numerical hygiene & math helpers
# ---------------------------------------------------------------------------


def _extract_columns(
    data: Sequence[Mapping[str, Any]] | Mapping[str, Sequence[Any]],
) -> tuple[dict[str, list[Any]], int]:
    """Normalize tidy row records, columnar dicts, or DataFrame-like inputs."""

    if hasattr(data, "to_dict") and hasattr(data, "columns") and not isinstance(data, Mapping):
        data = data.to_dict(orient="list")  # type: ignore[union-attr]

    if isinstance(data, Mapping):
        if not data:
            raise ValueError("Input data mapping must not be empty")
        columns: dict[str, list[Any]] = {}
        expected_len: int | None = None
        for key, raw_values in data.items():
            if isinstance(raw_values, (str, bytes)):
                raise TypeError(f"Column {key!r} must be a sequence, not {type(raw_values).__name__}")
            col_list = list(raw_values)
            if expected_len is None:
                expected_len = len(col_list)
            elif len(col_list) != expected_len:
                raise ValueError(
                    f"Column {key!r} length ({len(col_list)}) does not match expected length ({expected_len})"
                )
            columns[str(key)] = col_list
        if expected_len is None or expected_len == 0:
            raise ValueError("Input data must contain at least one row")
        return columns, expected_len

    if isinstance(data, (str, bytes)):
        raise TypeError("data must be a sequence of row dicts or a columnar mapping")

    rows = list(data)
    if not rows:
        raise ValueError("Input data must contain at least one row")
    if not all(isinstance(row, Mapping) for row in rows):
        raise TypeError("Row-based data must be a sequence of mappings")

    ordered_keys: list[str] = []
    seen: set[str] = set()
    for row in rows:
        for key in row.keys():
            s_key = str(key)
            if s_key not in seen:
                seen.add(s_key)
                ordered_keys.append(s_key)

    columns = {key: [row.get(key) for row in rows] for key in ordered_keys}
    return columns, len(rows)


def _find_column(
    columns: Mapping[str, Any],
    explicit: str | None,
    candidates: Sequence[str],
    role: str,
    *,
    required: bool = True,
) -> str | None:
    """Resolve an explicit or auto-detected column name (exact first, then case-insensitive)."""

    if explicit is not None:
        if explicit in columns:
            return explicit
        lower_map = {k.casefold(): k for k in columns}
        if explicit.casefold() in lower_map:
            return lower_map[explicit.casefold()]
        raise ValueError(
            f"Requested {role} column {explicit!r} not found in data columns {sorted(columns)}"
        )

    for cand in candidates:
        if cand in columns:
            return cand
    lower_map = {k.casefold(): k for k in columns}
    for cand in candidates:
        matched = lower_map.get(cand.casefold())
        if matched is not None:
            return matched

    if required:
        raise ValueError(
            f"Could not find {role} column (tried {list(candidates)}) in columns {sorted(columns)}"
        )
    return None


def _parse_optional_float(value: Any, name: str) -> float | None:
    """Parse a scalar value to finite float, or None for explicit NA/NaN; reject bool/inf."""

    if value is None:
        return None
    if isinstance(value, bool):
        raise TypeError(f"{name} must contain numeric values, not bool")
    if isinstance(value, str):
        token = value.strip()
        if token.casefold() in _NA_TOKENS:
            return None
        try:
            parsed = float(token)
        except ValueError as exc:
            raise ValueError(f"Non-numeric value {value!r} in {name}") from exc
    else:
        try:
            parsed = float(value)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"Non-numeric value {value!r} in {name}") from exc

    if math.isnan(parsed):
        return None
    if not math.isfinite(parsed):
        raise ValueError(f"Non-finite value {value!r} in {name}")
    return parsed


def _is_missing_label(value: Any) -> bool:
    if value is None:
        return True
    if isinstance(value, float) and math.isnan(value):
        return True
    if isinstance(value, str) and value.strip().casefold() in _NA_TOKENS:
        return True
    return False


def _validate_probability(p: float, name: str = "p-value") -> float:
    if p < 0.0 or p > 1.0:
        raise ValueError(f"{name} must lie in [0, 1], got {p!r}")
    return p


def _resolve_p_zero_cap(
    positive_p: Sequence[float],
    p_zero_cap: float | None,
) -> float:
    """Determine a finite strictly positive cap for exact p == 0.0 observations."""

    if p_zero_cap is not None:
        if isinstance(p_zero_cap, bool):
            raise TypeError("p_zero_cap must be a positive float, not bool")
        cap = float(p_zero_cap)
        if not math.isfinite(cap) or cap <= 0.0 or cap > 1.0:
            raise ValueError(f"p_zero_cap must be finite and in (0, 1], got {p_zero_cap!r}")
        return cap

    if positive_p:
        min_pos = min(positive_p)
        return max(1e-300, min(min_pos * 0.1, 1e-10))
    return 1e-300


def _resolve_de_preset(
    columns: Mapping[str, Any],
    preset: str | None,
) -> tuple[str | None, dict[str, Any]]:
    """Resolve DESeq2/edgeR/limma preset explicitly or via column auto-detection."""

    if preset is not None:
        key = preset.strip().casefold()
        if key not in DE_PRESETS:
            raise ValueError(
                f"Unknown differential expression preset {preset!r}; expected one of {sorted(DE_PRESETS)}"
            )
        return key, DE_PRESETS[key]

    col_set = set(columns.keys())
    col_lower = {k.casefold() for k in columns.keys()}
    for name, cfg in DE_PRESETS.items():
        if cfg["lfc_col"] in col_set and cfg["p_col"] in col_set:
            return name, cfg
    for name, cfg in DE_PRESETS.items():
        if cfg["lfc_col"].casefold() in col_lower and cfg["p_col"].casefold() in col_lower:
            return name, cfg
    return None, {}


def _normal_quantile_acklam(p: float) -> float:
    """Rational approximation to standard normal quantile Phi^-1(p) (pure stdlib fallback)."""

    a = (
        -3.969683028665376e01,
        2.209460984245205e02,
        -2.759285104469687e02,
        1.383577518672690e02,
        -3.066479806614716e01,
        2.506628277459239e00,
    )
    b = (
        -5.447609879822406e01,
        1.615858368580409e02,
        -1.556989798598866e02,
        6.680131188771972e01,
        -1.328068155288572e01,
    )
    c = (
        -7.784894002430293e-03,
        -3.223964580411365e-01,
        -2.400758277161838e00,
        -2.549732539343734e00,
        4.374664141464968e00,
        2.938163982698783e00,
    )
    d = (
        7.784695709041462e-03,
        3.224671290700398e-01,
        2.445134137142996e00,
        3.754408661907416e00,
    )
    p_low = 0.02425
    p_high = 1.0 - p_low
    if p < p_low:
        q = math.sqrt(-2.0 * math.log(p))
        return (((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5]) / (
            ((((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q) + 1.0
        )
    if p <= p_high:
        q = p - 0.5
        r = q * q
        return (
            (((((a[0] * r + a[1]) * r + a[2]) * r + a[3]) * r + a[4]) * r + a[5]) * q
        ) / ((((((b[0] * r + b[1]) * r + b[2]) * r + b[3]) * r + b[4]) * r) + 1.0)
    q = math.sqrt(-2.0 * math.log(1.0 - p))
    return -(((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5]) / (
        ((((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q) + 1.0
    )


def _compute_lambda_gc(pvalues: np.ndarray) -> float:
    """Compute genomic inflation factor lambda_GC = median(chi2_1_obs) / chi2.ppf(0.5, df=1)."""

    clamped = np.clip(pvalues, 1e-300, 1.0)
    try:
        from scipy.stats import chi2

        chi2_obs = chi2.isf(clamped, df=1)
        denom = float(chi2.ppf(0.5, df=1))
        return float(np.median(chi2_obs) / denom)
    except ImportError:
        chi2_vals = np.array(
            [
                0.0 if pv >= 1.0 else (_normal_quantile_acklam(0.5 * pv) ** 2)
                for pv in clamped
            ],
            dtype=np.float64,
        )
        return float(np.median(chi2_vals) / _CHI2_DF1_MEDIAN)


def _qq_ci_band(
    n: int,
    ci_level: float,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Compute expected -log10(p) and order-statistic confidence band bounds."""

    if n <= 400:
        ks = np.arange(1, n + 1, dtype=np.float64)
    else:
        tail = np.arange(1, min(101, n + 1), dtype=np.float64)
        body = np.unique(
            np.round(np.geomspace(min(101, n), n, num=220)).astype(np.int64)
        ).astype(np.float64)
        ks = np.unique(np.concatenate([tail, body]))

    exp_p = (ks - 0.5) / float(n)
    x_ci = -np.log10(exp_p)
    alpha_half = (1.0 - ci_level) / 2.0

    try:
        from scipy.stats import beta

        p_upper_tail = np.clip(beta.ppf(alpha_half, ks, n - ks + 1.0), 1e-300, 1.0)
        p_lower_tail = np.clip(beta.ppf(1.0 - alpha_half, ks, n - ks + 1.0), 1e-300, 1.0)
    except ImportError:
        z = abs(_normal_quantile_acklam(alpha_half))
        mean_k = ks / (n + 1.0)
        sd_k = np.sqrt(ks * (n - ks + 1.0) / (((n + 1.0) ** 2) * (n + 2.0)))
        p_upper_tail = np.clip(mean_k - z * sd_k, 1e-300, 1.0)
        p_lower_tail = np.clip(mean_k + z * sd_k, 1e-300, 1.0)

    y_lo = -np.log10(p_lower_tail)
    y_hi = -np.log10(p_upper_tail)
    order = np.argsort(x_ci)
    return x_ci[order], y_lo[order], y_hi[order]


def _normalize_chromosome(raw: Any) -> tuple[tuple[int, int, str], str]:
    """Return canonical sort key and concise display label for a chromosome name."""

    text = str(raw).strip()
    if text.casefold().startswith("chr"):
        short = text[3:]
    else:
        short = text
    short = short.strip()
    upper = short.upper()

    if upper.isdigit():
        num = int(upper)
        return (0, num, upper), str(num)
    if upper == "X":
        return (1, 23, "X"), "X"
    if upper == "Y":
        return (1, 24, "Y"), "Y"
    if upper in {"XY", "PAR"}:
        return (1, 25, upper), upper
    if upper in {"M", "MT", "MITO"}:
        return (1, 26, "MT"), "MT"
    return (2, 0, upper), short or text


def _truncate_label(text: str, max_chars: int) -> str:
    cleaned = text.strip()
    if max_chars <= 3 or len(cleaned) <= max_chars:
        return cleaned
    return cleaned[: max_chars - 3].rstrip() + "..."


# ---------------------------------------------------------------------------
# Feature #41: Volcano & MA Plots
# ---------------------------------------------------------------------------


def make_volcano_plot(
    ax: Axes,
    data: Sequence[Mapping[str, Any]] | Mapping[str, Sequence[Any]],
    *,
    preset: str | None = None,
    lfc_col: str | None = None,
    p_col: str | None = None,
    label_col: str | None = None,
    fc_threshold: float = 1.0,
    alpha: float = 0.05,
    top_n: int = 10,
    highlight_genes: Sequence[str] | None = None,
    p_zero_cap: float | None = None,
    colors: Mapping[str, str] | None = None,
    point_size: float = 18.0,
    alpha_points: float = 0.78,
    xlabel: str | None = None,
    ylabel: str | None = None,
    title: str | None = None,
    show_legend: bool = True,
    show_counts_note: bool = True,
) -> dict[str, Any]:
    """Render a differential expression volcano plot with explicit NA and ``padj == 0`` hygiene.

    Supports DESeq2 (``log2FoldChange``/``padj``), edgeR (``logFC``/``FDR``),
    and limma (``logFC``/``adj.P.Val``) presets or auto-detection.
    """

    if isinstance(fc_threshold, bool) or not math.isfinite(float(fc_threshold)) or float(fc_threshold) < 0.0:
        raise ValueError(f"fc_threshold must be a finite non-negative number, got {fc_threshold!r}")
    if isinstance(alpha, bool) or not math.isfinite(float(alpha)) or not (0.0 < float(alpha) <= 1.0):
        raise ValueError(f"alpha must be finite and in (0, 1], got {alpha!r}")
    if isinstance(top_n, bool) or not isinstance(top_n, int) or top_n < 0:
        raise ValueError(f"top_n must be a non-negative integer, got {top_n!r}")

    fc_thr = float(fc_threshold)
    alpha_val = float(alpha)

    columns, total_n = _extract_columns(data)
    resolved_preset, preset_cfg = _resolve_de_preset(columns, preset)

    lfc_candidates = (
        [preset_cfg["lfc_col"]] if "lfc_col" in preset_cfg else []
    ) + ["log2FoldChange", "logFC", "log2fc", "lfc", "fc"]
    p_candidates = (
        [preset_cfg["p_col"]] if "p_col" in preset_cfg else []
    ) + ["padj", "FDR", "adj.P.Val", "p_adj", "qvalue", "pvalue", "p_value", "p"]
    label_candidates = ["gene", "symbol", "gene_name", "gene_id", "feature", "name", "id", "label"]

    resolved_lfc_col = _find_column(columns, lfc_col, lfc_candidates, "log fold change")
    resolved_p_col = _find_column(columns, p_col, p_candidates, "adjusted p-value")
    resolved_label_col = _find_column(columns, label_col, label_candidates, "gene label", required=False)
    assert resolved_lfc_col is not None and resolved_p_col is not None

    raw_lfc = columns[resolved_lfc_col]
    raw_p = columns[resolved_p_col]
    raw_labels = columns[resolved_label_col] if resolved_label_col is not None else [None] * total_n

    eval_lfc: list[float] = []
    eval_p: list[float] = []
    eval_labels: list[str] = []
    na_excluded_n = 0

    for idx in range(total_n):
        lfc_v = _parse_optional_float(raw_lfc[idx], resolved_lfc_col)
        p_v = _parse_optional_float(raw_p[idx], resolved_p_col)
        if lfc_v is None or p_v is None:
            na_excluded_n += 1
            continue
        _validate_probability(p_v, resolved_p_col)
        eval_lfc.append(lfc_v)
        eval_p.append(p_v)
        lbl = "" if _is_missing_label(raw_labels[idx]) else str(raw_labels[idx]).strip()
        eval_labels.append(lbl)

    evaluable_n = len(eval_lfc)
    if evaluable_n == 0:
        raise ValueError("No evaluable rows remain after excluding NA values")

    pos_p = [pv for pv in eval_p if pv > 0.0]
    zero_mask = np.array([pv == 0.0 for pv in eval_p], dtype=bool)
    zero_padj_capped_n = int(np.sum(zero_mask))
    effective_cap = _resolve_p_zero_cap(pos_p, p_zero_cap) if zero_padj_capped_n > 0 else None

    lfc_arr = np.asarray(eval_lfc, dtype=np.float64)
    p_arr = np.asarray(eval_p, dtype=np.float64)
    p_plot = np.where(zero_mask, effective_cap if effective_cap is not None else 1e-300, p_arr)
    neg_log10_p = -np.log10(p_plot)

    up_mask = (p_arr < alpha_val) & (lfc_arr >= fc_thr)
    down_mask = (p_arr < alpha_val) & (lfc_arr <= -fc_thr)
    ns_mask = ~(up_mask | down_mask)

    up_n = int(np.sum(up_mask))
    down_n = int(np.sum(down_mask))
    ns_n = int(np.sum(ns_mask))

    palette_map = {
        "up": PALETTE["red_strong"],
        "down": PALETTE["blue_main"],
        "ns": PALETTE["neutral"],
    }
    if colors:
        palette_map.update(colors)

    # Plot uncapped and capped points into disjoint collections so every evaluable
    # gene is rendered exactly once and capped p==0 points use a distinct '^' shape.
    groups_spec = [
        ("ns", ns_mask, palette_map["ns"], f"NS ({ns_n})", 2),
        ("down", down_mask, palette_map["down"], f"Down ({down_n})", 3),
        ("up", up_mask, palette_map["up"], f"Up ({up_n})", 4),
    ]
    capped_legend_added = False
    for _key, cat_mask, col_hex, legend_lbl, zorder in groups_spec:
        uncapped = cat_mask & (~zero_mask)
        capped = cat_mask & zero_mask
        if np.any(uncapped):
            ax.scatter(
                lfc_arr[uncapped],
                neg_log10_p[uncapped],
                s=point_size,
                c=col_hex,
                alpha=alpha_points,
                marker="o",
                edgecolors="none",
                label=legend_lbl,
                zorder=zorder,
            )
            cat_labeled = True
        else:
            cat_labeled = False

        if np.any(capped):
            cap_lbl = (
                legend_lbl
                if not cat_labeled
                else (f"p=0 capped ({zero_padj_capped_n})" if not capped_legend_added else None)
            )
            if cap_lbl and cap_lbl.startswith("p=0"):
                capped_legend_added = True
            ax.scatter(
                lfc_arr[capped],
                neg_log10_p[capped],
                s=point_size * 1.45,
                c=col_hex,
                alpha=min(1.0, alpha_points + 0.12),
                marker="^",
                edgecolors=PALETTE["gray_deep"],
                linewidths=0.6,
                label=cap_lbl,
                zorder=zorder + 1,
            )

    if zero_padj_capped_n > 0 and not capped_legend_added and show_legend:
        ax.plot(
            [],
            [],
            linestyle="none",
            marker="^",
            markersize=5.5,
            markerfacecolor=PALETTE["gray_mid"],
            markeredgecolor=PALETTE["gray_deep"],
            label=f"p=0 capped (<= {effective_cap:.1e})",
        )

    # Reference threshold lines
    ax.axhline(
        -math.log10(alpha_val),
        color=PALETTE["gray_mid"],
        linestyle="--",
        linewidth=1.0,
        zorder=1,
    )
    if fc_thr > 0.0:
        ax.axvline(-fc_thr, color=PALETTE["gray_mid"], linestyle="--", linewidth=1.0, zorder=1)
        ax.axvline(fc_thr, color=PALETTE["gray_mid"], linestyle="--", linewidth=1.0, zorder=1)

    # Gene labels: explicit highlight_genes + top_n significant genes
    labeled_indices: list[int] = []
    seen_idx: set[int] = set()

    if highlight_genes:
        wanted = {str(g).strip() for g in highlight_genes if str(g).strip()}
        for idx, lbl in enumerate(eval_labels):
            if lbl and lbl in wanted and idx not in seen_idx:
                labeled_indices.append(idx)
                seen_idx.add(idx)

    if top_n > 0 and resolved_label_col is not None:
        sig_indices = [
            idx
            for idx in range(evaluable_n)
            if (up_mask[idx] or down_mask[idx]) and eval_labels[idx]
        ]
        sig_indices.sort(key=lambda i: (p_arr[i], -abs(lfc_arr[i]), eval_labels[i]))
        for idx in sig_indices:
            if len(labeled_indices) >= top_n + (len(highlight_genes) if highlight_genes else 0):
                break
            if idx not in seen_idx:
                labeled_indices.append(idx)
                seen_idx.add(idx)

    labeled_genes: list[str] = []
    max_y = float(np.max(neg_log10_p)) if evaluable_n > 0 else 1.0
    y_headroom = max(max_y * 1.15, -math.log10(alpha_val) * 1.25, 1.0)
    ax.set_ylim(bottom=0.0, top=y_headroom)

    # Deterministic slight vertical stagger to avoid direct overlap on tied y (e.g. capped p==0)
    placed_xy: list[tuple[float, float]] = []
    x_span = max(float(np.ptp(lfc_arr)), 1.0)
    y_span = max(y_headroom, 1.0)
    for idx in labeled_indices:
        name = eval_labels[idx]
        if not name:
            continue
        x_pt = float(lfc_arr[idx])
        y_pt = float(neg_log10_p[idx])
        dy_offset = 4.0
        for px, py in placed_xy:
            if abs(x_pt - px) / x_span < 0.14 and abs(y_pt - py) / y_span < 0.08:
                dy_offset += 9.0
        ha = "left" if x_pt >= 0 else "right"
        dx_offset = 4.0 if x_pt >= 0 else -4.0
        ax.annotate(
            name,
            xy=(x_pt, y_pt),
            xytext=(dx_offset, dy_offset),
            textcoords="offset points",
            fontsize=max(7.0, float(ax.xaxis.label.get_fontsize()) * 0.8),
            ha=ha,
            va="bottom",
            color=PALETTE["gray_deep"],
            zorder=6,
        )
        placed_xy.append((x_pt, y_pt))
        labeled_genes.append(name)

    ax.set_xlabel(xlabel or f"{resolved_lfc_col} (log2 fold change)")
    ax.set_ylabel(ylabel or f"-log10({resolved_p_col})")
    if title:
        ax.set_title(title)

    if show_legend:
        ax.legend(frameon=False, loc="best", markerscale=1.1)

    if show_counts_note and (na_excluded_n > 0 or zero_padj_capped_n > 0):
        parts = [f"n = {evaluable_n}"]
        if na_excluded_n > 0:
            parts.append(f"NA excluded = {na_excluded_n}")
        if zero_padj_capped_n > 0:
            parts.append(f"p=0 capped = {zero_padj_capped_n}")
        ax.text(
            0.01,
            0.99,
            "; ".join(parts),
            transform=ax.transAxes,
            ha="left",
            va="top",
            fontsize=7.5,
            color=PALETTE["gray_dark"],
        )

    return {
        "preset": resolved_preset,
        "lfc_col": resolved_lfc_col,
        "p_col": resolved_p_col,
        "label_col": resolved_label_col,
        "total_n": total_n,
        "evaluable_n": evaluable_n,
        "na_excluded_n": na_excluded_n,
        "excluded_na_n": na_excluded_n,
        "zero_padj_capped_n": zero_padj_capped_n,
        "p_zero_count": zero_padj_capped_n,
        "p_zero_cap": effective_cap,
        "up_n": up_n,
        "down_n": down_n,
        "ns_n": ns_n,
        "labeled_genes": labeled_genes,
        "fc_threshold": fc_thr,
        "alpha": alpha_val,
    }


def make_ma_plot(
    ax: Axes,
    data: Sequence[Mapping[str, Any]] | Mapping[str, Sequence[Any]],
    *,
    preset: str | None = None,
    expr_col: str | None = None,
    lfc_col: str | None = None,
    p_col: str | None = None,
    label_col: str | None = None,
    alpha: float = 0.05,
    fc_threshold: float = 0.0,
    top_n: int = 0,
    highlight_genes: Sequence[str] | None = None,
    log_expr: bool | None = None,
    colors: Mapping[str, str] | None = None,
    point_size: float = 16.0,
    alpha_points: float = 0.74,
    xlabel: str | None = None,
    ylabel: str | None = None,
    title: str | None = None,
    show_legend: bool = True,
    show_counts_note: bool = True,
) -> dict[str, Any]:
    """Render an MA plot (mean abundance vs log fold change) with explicit NA exclusion."""

    if isinstance(fc_threshold, bool) or not math.isfinite(float(fc_threshold)) or float(fc_threshold) < 0.0:
        raise ValueError(f"fc_threshold must be a finite non-negative number, got {fc_threshold!r}")
    if isinstance(alpha, bool) or not math.isfinite(float(alpha)) or not (0.0 < float(alpha) <= 1.0):
        raise ValueError(f"alpha must be finite and in (0, 1], got {alpha!r}")

    fc_thr = float(fc_threshold)
    alpha_val = float(alpha)

    columns, total_n = _extract_columns(data)
    resolved_preset, preset_cfg = _resolve_de_preset(columns, preset)

    expr_candidates = (
        [preset_cfg["expr_col"]] if "expr_col" in preset_cfg else []
    ) + ["baseMean", "logCPM", "AveExpr", "mean_expr", "ave_expr", "expression", "A"]
    lfc_candidates = (
        [preset_cfg["lfc_col"]] if "lfc_col" in preset_cfg else []
    ) + ["log2FoldChange", "logFC", "log2fc", "lfc", "M"]
    p_candidates = (
        [preset_cfg["p_col"]] if "p_col" in preset_cfg else []
    ) + ["padj", "FDR", "adj.P.Val", "p_adj", "qvalue", "pvalue", "p_value", "p"]
    label_candidates = ["gene", "symbol", "gene_name", "gene_id", "feature", "name", "id", "label"]

    resolved_expr_col = _find_column(columns, expr_col, expr_candidates, "mean expression")
    resolved_lfc_col = _find_column(columns, lfc_col, lfc_candidates, "log fold change")
    resolved_p_col = _find_column(columns, p_col, p_candidates, "adjusted p-value", required=False)
    resolved_label_col = _find_column(columns, label_col, label_candidates, "gene label", required=False)
    assert resolved_expr_col is not None and resolved_lfc_col is not None

    if log_expr is None:
        if "log_expr" in preset_cfg:
            use_log_expr = bool(preset_cfg["log_expr"])
        else:
            use_log_expr = resolved_expr_col.casefold() in {"basemean", "mean_counts", "counts"}
    else:
        use_log_expr = bool(log_expr)

    raw_expr = columns[resolved_expr_col]
    raw_lfc = columns[resolved_lfc_col]
    raw_p = columns[resolved_p_col] if resolved_p_col is not None else None
    raw_labels = columns[resolved_label_col] if resolved_label_col is not None else [None] * total_n

    eval_expr: list[float] = []
    eval_lfc: list[float] = []
    eval_p: list[float] = []
    eval_labels: list[str] = []
    na_excluded_n = 0

    for idx in range(total_n):
        expr_v = _parse_optional_float(raw_expr[idx], resolved_expr_col)
        lfc_v = _parse_optional_float(raw_lfc[idx], resolved_lfc_col)
        p_v = _parse_optional_float(raw_p[idx], resolved_p_col) if raw_p is not None and resolved_p_col else 1.0
        if expr_v is None or lfc_v is None or p_v is None:
            na_excluded_n += 1
            continue
        if raw_p is not None and resolved_p_col is not None:
            _validate_probability(p_v, resolved_p_col)
        if use_log_expr and expr_v < 0.0:
            raise ValueError(
                f"Negative expression value {expr_v!r} in {resolved_expr_col!r} cannot be log10-transformed"
            )
        eval_expr.append(expr_v)
        eval_lfc.append(lfc_v)
        eval_p.append(p_v)
        lbl = "" if _is_missing_label(raw_labels[idx]) else str(raw_labels[idx]).strip()
        eval_labels.append(lbl)

    evaluable_n = len(eval_lfc)
    if evaluable_n == 0:
        raise ValueError("No evaluable rows remain after excluding NA values")

    expr_arr = np.asarray(eval_expr, dtype=np.float64)
    x_vals = np.log10(expr_arr + 1.0) if use_log_expr else expr_arr
    lfc_arr = np.asarray(eval_lfc, dtype=np.float64)
    p_arr = np.asarray(eval_p, dtype=np.float64)

    if resolved_p_col is not None:
        if fc_thr > 0.0:
            up_mask = (p_arr < alpha_val) & (lfc_arr >= fc_thr)
            down_mask = (p_arr < alpha_val) & (lfc_arr <= -fc_thr)
        else:
            up_mask = (p_arr < alpha_val) & (lfc_arr > 0.0)
            down_mask = (p_arr < alpha_val) & (lfc_arr < 0.0)
    else:
        up_mask = np.zeros(evaluable_n, dtype=bool)
        down_mask = np.zeros(evaluable_n, dtype=bool)
    ns_mask = ~(up_mask | down_mask)

    up_n = int(np.sum(up_mask))
    down_n = int(np.sum(down_mask))
    ns_n = int(np.sum(ns_mask))

    palette_map = {
        "up": PALETTE["red_strong"],
        "down": PALETTE["blue_main"],
        "ns": PALETTE["neutral"],
    }
    if colors:
        palette_map.update(colors)

    if np.any(ns_mask):
        ax.scatter(
            x_vals[ns_mask],
            lfc_arr[ns_mask],
            s=point_size,
            c=palette_map["ns"],
            alpha=alpha_points,
            edgecolors="none",
            label=f"NS ({ns_n})",
            zorder=2,
        )
    if np.any(down_mask):
        ax.scatter(
            x_vals[down_mask],
            lfc_arr[down_mask],
            s=point_size,
            c=palette_map["down"],
            alpha=alpha_points,
            edgecolors="none",
            label=f"Down ({down_n})",
            zorder=3,
        )
    if np.any(up_mask):
        ax.scatter(
            x_vals[up_mask],
            lfc_arr[up_mask],
            s=point_size,
            c=palette_map["up"],
            alpha=alpha_points,
            edgecolors="none",
            label=f"Up ({up_n})",
            zorder=4,
        )

    ax.axhline(0.0, color=PALETTE["gray_dark"], linestyle="--", linewidth=1.1, zorder=1)
    if fc_thr > 0.0:
        ax.axhline(fc_thr, color=PALETTE["gray_mid"], linestyle=":", linewidth=0.9, zorder=1)
        ax.axhline(-fc_thr, color=PALETTE["gray_mid"], linestyle=":", linewidth=0.9, zorder=1)

    labeled_genes: list[str] = []
    if (top_n > 0 or highlight_genes) and resolved_label_col is not None:
        selected: list[int] = []
        seen_idx: set[int] = set()
        if highlight_genes:
            wanted = {str(g).strip() for g in highlight_genes if str(g).strip()}
            for idx, lbl in enumerate(eval_labels):
                if lbl in wanted and idx not in seen_idx:
                    selected.append(idx)
                    seen_idx.add(idx)
        if top_n > 0:
            sig_idx = [i for i in range(evaluable_n) if (up_mask[i] or down_mask[i]) and eval_labels[i]]
            sig_idx.sort(key=lambda i: (p_arr[i], -abs(lfc_arr[i]), eval_labels[i]))
            for idx in sig_idx[:top_n]:
                if idx not in seen_idx:
                    selected.append(idx)
                    seen_idx.add(idx)
        for idx in selected:
            ax.annotate(
                eval_labels[idx],
                xy=(float(x_vals[idx]), float(lfc_arr[idx])),
                xytext=(4.0, 3.0),
                textcoords="offset points",
                fontsize=7.5,
                color=PALETTE["gray_deep"],
                zorder=5,
            )
            labeled_genes.append(eval_labels[idx])

    default_xlabel = f"log10({resolved_expr_col} + 1)" if use_log_expr else resolved_expr_col
    ax.set_xlabel(xlabel or default_xlabel)
    ax.set_ylabel(ylabel or f"{resolved_lfc_col} (log2 fold change)")
    if title:
        ax.set_title(title)

    if show_legend and resolved_p_col is not None:
        ax.legend(frameon=False, loc="best")

    if show_counts_note and na_excluded_n > 0:
        ax.text(
            0.01,
            0.99,
            f"n = {evaluable_n}; NA excluded = {na_excluded_n}",
            transform=ax.transAxes,
            ha="left",
            va="top",
            fontsize=7.5,
            color=PALETTE["gray_dark"],
        )

    return {
        "preset": resolved_preset,
        "expr_col": resolved_expr_col,
        "lfc_col": resolved_lfc_col,
        "p_col": resolved_p_col,
        "total_n": total_n,
        "evaluable_n": evaluable_n,
        "na_excluded_n": na_excluded_n,
        "excluded_na_n": na_excluded_n,
        "up_n": up_n,
        "down_n": down_n,
        "ns_n": ns_n,
        "labeled_genes": labeled_genes,
        "log_expr": use_log_expr,
        "alpha": alpha_val,
        "fc_threshold": fc_thr,
    }


# ---------------------------------------------------------------------------
# Feature #42: Manhattan & QQ Plots
# ---------------------------------------------------------------------------


def make_manhattan_plot(
    ax: Axes,
    data: Sequence[Mapping[str, Any]] | Mapping[str, Sequence[Any]],
    *,
    chr_col: str | None = None,
    pos_col: str | None = None,
    p_col: str | None = None,
    snp_col: str | None = None,
    genome_wide: float | None = 5e-8,
    suggestive: float | None = 1e-5,
    rasterize_threshold: int = 5000,
    p_zero_cap: float | None = None,
    top_n: int = 0,
    colors: Sequence[str] | None = None,
    highlight_color: str = PALETTE["red_strong"],
    point_size: float = 8.0,
    alpha_points: float = 0.8,
    xlabel: str = "Chromosome",
    ylabel: str = "-log10(p)",
    title: str | None = None,
) -> dict[str, Any]:
    """Render a GWAS Manhattan plot with canonical chromosome ordering and controlled rasterization."""

    if genome_wide is not None and (
        isinstance(genome_wide, bool) or not math.isfinite(float(genome_wide)) or not (0.0 < float(genome_wide) <= 1.0)
    ):
        raise ValueError(f"genome_wide threshold must be in (0, 1], got {genome_wide!r}")
    if suggestive is not None and (
        isinstance(suggestive, bool) or not math.isfinite(float(suggestive)) or not (0.0 < float(suggestive) <= 1.0)
    ):
        raise ValueError(f"suggestive threshold must be in (0, 1], got {suggestive!r}")
    if isinstance(rasterize_threshold, bool) or not isinstance(rasterize_threshold, int) or rasterize_threshold < 0:
        raise ValueError(f"rasterize_threshold must be a non-negative integer, got {rasterize_threshold!r}")

    columns, total_n = _extract_columns(data)
    resolved_chr_col = _find_column(
        columns, chr_col, ["chromosome", "chr", "chrom", "CHR", "#CHROM"], "chromosome"
    )
    resolved_pos_col = _find_column(
        columns, pos_col, ["position", "pos", "bp", "BP", "POS"], "genomic position"
    )
    resolved_p_col = _find_column(
        columns, p_col, ["pvalue", "p_value", "p", "P", "pval", "padj"], "p-value"
    )
    resolved_snp_col = _find_column(
        columns, snp_col, ["snp", "SNP", "rsid", "variant", "marker", "id"], "SNP identifier", required=False
    )
    assert resolved_chr_col is not None and resolved_pos_col is not None and resolved_p_col is not None

    raw_chr = columns[resolved_chr_col]
    raw_pos = columns[resolved_pos_col]
    raw_p = columns[resolved_p_col]
    raw_snp = columns[resolved_snp_col] if resolved_snp_col is not None else [None] * total_n

    by_chr: dict[tuple[int, int, str], dict[str, Any]] = {}
    na_excluded_n = 0
    positive_p: list[float] = []
    zero_p_capped_n = 0

    for idx in range(total_n):
        ch_raw = raw_chr[idx]
        pos_v = _parse_optional_float(raw_pos[idx], resolved_pos_col)
        p_v = _parse_optional_float(raw_p[idx], resolved_p_col)
        if _is_missing_label(ch_raw) or pos_v is None or p_v is None:
            na_excluded_n += 1
            continue
        if pos_v < 0.0:
            raise ValueError(f"Genomic position must be non-negative, got {pos_v!r}")
        _validate_probability(p_v, resolved_p_col)
        if p_v == 0.0:
            zero_p_capped_n += 1
        else:
            positive_p.append(p_v)

        sort_key, disp_label = _normalize_chromosome(ch_raw)
        bucket = by_chr.setdefault(sort_key, {"label": disp_label, "rows": []})
        snp_lbl = "" if _is_missing_label(raw_snp[idx]) else str(raw_snp[idx]).strip()
        bucket["rows"].append((pos_v, p_v, snp_lbl))

    evaluable_n = total_n - na_excluded_n
    if evaluable_n == 0:
        raise ValueError("No evaluable GWAS rows remain after excluding NA values")

    effective_cap = _resolve_p_zero_cap(positive_p, p_zero_cap) if zero_p_capped_n > 0 else None

    ordered_keys = sorted(by_chr.keys())
    spans: list[float] = []
    for key in ordered_keys:
        positions = [item[0] for item in by_chr[key]["rows"]]
        spans.append(max(positions) - min(positions))
    nonzero_spans = [sp for sp in spans if sp > 0.0]
    chr_gap = (0.04 * float(np.median(nonzero_spans))) if nonzero_spans else 1.0

    alt_colors = _resolve_colors(colors) if colors is not None else [PALETTE["blue_main"], PALETTE["teal"]]
    if len(alt_colors) == 1:
        alt_colors = [alt_colors[0], PALETTE["blue_secondary"]]

    bg_x: list[np.ndarray] = []
    bg_y: list[np.ndarray] = []
    bg_c: list[str] = []

    sig_x_list: list[float] = []
    sig_y_list: list[float] = []
    sig_meta: list[tuple[float, float, float, str]] = []

    cap_x_list: list[float] = []
    cap_y_list: list[float] = []

    tick_positions: list[float] = []
    tick_labels: list[str] = []
    ordered_chrs: list[str] = []

    gw_hits_n = 0
    sug_hits_n = 0
    offset = 0.0

    for chr_idx, key in enumerate(ordered_keys):
        bucket = by_chr[key]
        label = bucket["label"]
        rows = sorted(bucket["rows"], key=lambda item: item[0])
        pos_arr = np.asarray([item[0] for item in rows], dtype=np.float64)
        p_arr = np.asarray([item[1] for item in rows], dtype=np.float64)
        snps = [item[2] for item in rows]

        min_pos = float(pos_arr[0])
        cum_x = offset + (pos_arr - min_pos)
        tick_positions.append(float(0.5 * (cum_x[0] + cum_x[-1])))
        tick_labels.append(label)
        ordered_chrs.append(label)
        offset = float(cum_x[-1]) + chr_gap

        is_zero = p_arr == 0.0
        p_plot = np.where(is_zero, effective_cap if effective_cap is not None else 1e-300, p_arr)
        y_vals = -np.log10(p_plot)

        is_gw = (p_arr < genome_wide) if genome_wide is not None else np.zeros(len(p_arr), dtype=bool)
        is_sug = (p_arr < suggestive) if suggestive is not None else np.zeros(len(p_arr), dtype=bool)
        gw_hits_n += int(np.sum(is_gw))
        sug_hits_n += int(np.sum(is_sug))

        is_bg = (~is_zero) & (~is_gw)
        if np.any(is_bg):
            bg_x.append(cum_x[is_bg])
            bg_y.append(y_vals[is_bg])
            bg_c.extend([alt_colors[chr_idx % 2]] * int(np.sum(is_bg)))

        is_sig_uncapped = (~is_zero) & is_gw
        if np.any(is_sig_uncapped):
            for idx_s in np.flatnonzero(is_sig_uncapped):
                sig_x_list.append(float(cum_x[idx_s]))
                sig_y_list.append(float(y_vals[idx_s]))
                sig_meta.append((float(p_arr[idx_s]), float(cum_x[idx_s]), float(y_vals[idx_s]), snps[idx_s]))

        if np.any(is_zero):
            for idx_z in np.flatnonzero(is_zero):
                cap_x_list.append(float(cum_x[idx_z]))
                cap_y_list.append(float(y_vals[idx_z]))
                sig_meta.append((0.0, float(cum_x[idx_z]), float(y_vals[idx_z]), snps[idx_z]))

    should_rasterize = evaluable_n > rasterize_threshold

    if bg_x:
        all_bg_x = np.concatenate(bg_x)
        all_bg_y = np.concatenate(bg_y)
        bg_coll = ax.scatter(
            all_bg_x,
            all_bg_y,
            s=point_size,
            c=bg_c,
            alpha=alpha_points,
            edgecolors="none",
            zorder=2,
        )
        if should_rasterize:
            bg_coll.set_rasterized(True)

    if sig_x_list:
        sig_coll = ax.scatter(
            np.asarray(sig_x_list, dtype=np.float64),
            np.asarray(sig_y_list, dtype=np.float64),
            s=point_size * 1.45,
            c=highlight_color,
            alpha=min(1.0, alpha_points + 0.15),
            edgecolors="none",
            zorder=4,
        )
        if len(sig_x_list) > rasterize_threshold:
            sig_coll.set_rasterized(True)

    if cap_x_list:
        cap_coll = ax.scatter(
            np.asarray(cap_x_list, dtype=np.float64),
            np.asarray(cap_y_list, dtype=np.float64),
            s=point_size * 1.85,
            c=highlight_color,
            marker="^",
            edgecolors=PALETTE["gray_deep"],
            linewidths=0.6,
            zorder=5,
        )
        if len(cap_x_list) > rasterize_threshold:
            cap_coll.set_rasterized(True)

    # Vector threshold lines
    max_y_obs = max(
        [float(np.max(arr)) for arr in bg_y] + sig_y_list + cap_y_list + [1.0]
    )
    if genome_wide is not None:
        gw_y = -math.log10(float(genome_wide))
        ax.axhline(gw_y, color=PALETTE["red_strong"], linestyle="--", linewidth=1.0, zorder=3)
        max_y_obs = max(max_y_obs, gw_y)
    if suggestive is not None:
        sug_y = -math.log10(float(suggestive))
        ax.axhline(sug_y, color=PALETTE["gray_mid"], linestyle=":", linewidth=0.95, zorder=3)
        max_y_obs = max(max_y_obs, sug_y)

    # Optional top hit SNP annotations (vector text)
    labeled_snps: list[str] = []
    if top_n > 0 and sig_meta:
        sig_meta.sort(key=lambda item: (item[0], -item[2], item[3]))
        for _p, sx, sy, snp_lbl in sig_meta:
            if not snp_lbl:
                continue
            ax.annotate(
                snp_lbl,
                xy=(sx, sy),
                xytext=(3.0, 3.0),
                textcoords="offset points",
                fontsize=7.0,
                color=PALETTE["gray_deep"],
                zorder=6,
            )
            labeled_snps.append(snp_lbl)
            if len(labeled_snps) >= top_n:
                break

    ax.set_xticks(tick_positions)
    tick_fontsize = 7.0 if len(tick_labels) > 14 else None
    ax.set_xticklabels(tick_labels, fontsize=tick_fontsize)
    ax.set_ylim(bottom=0.0, top=max_y_obs * 1.12)
    ax.set_xlabel(xlabel)
    ax.set_ylabel(ylabel)
    if title:
        ax.set_title(title)

    return {
        "chr_col": resolved_chr_col,
        "pos_col": resolved_pos_col,
        "p_col": resolved_p_col,
        "total_n": total_n,
        "evaluable_n": evaluable_n,
        "na_excluded_n": na_excluded_n,
        "excluded_na_n": na_excluded_n,
        "zero_p_capped_n": zero_p_capped_n,
        "p_zero_count": zero_p_capped_n,
        "p_zero_cap": effective_cap,
        "chromosomes": ordered_chrs,
        "genome_wide_hits_n": gw_hits_n,
        "suggestive_hits_n": sug_hits_n,
        "labeled_snps": labeled_snps,
        "rasterized": should_rasterize,
    }


def make_qq_plot(
    ax: Axes,
    pvalues: Sequence[Any] | Mapping[str, Sequence[Any]],
    *,
    p_col: str | None = None,
    show_lambda_gc: bool = True,
    show_ci: bool = True,
    ci_level: float = 0.95,
    rasterize_threshold: int = 5000,
    p_zero_cap: float | None = None,
    color: str = PALETTE["blue_main"],
    ci_color: str = PALETTE["neutral"],
    point_size: float = 12.0,
    alpha_points: float = 0.82,
    xlabel: str = "Expected -log10(p)",
    ylabel: str = "Observed -log10(p)",
    title: str | None = None,
) -> dict[str, Any]:
    """Render a GWAS QQ plot with exact genomic inflation factor ``lambda_gc`` and 95% beta CI band."""

    if isinstance(ci_level, bool) or not math.isfinite(float(ci_level)) or not (0.0 < float(ci_level) < 1.0):
        raise ValueError(f"ci_level must be in (0, 1), got {ci_level!r}")
    if isinstance(rasterize_threshold, bool) or not isinstance(rasterize_threshold, int) or rasterize_threshold < 0:
        raise ValueError(f"rasterize_threshold must be a non-negative integer, got {rasterize_threshold!r}")

    # Accept 1D p-value sequence, row dicts, or columnar mapping
    raw_values: list[Any]
    if isinstance(pvalues, Mapping) or (
        hasattr(pvalues, "to_dict") and hasattr(pvalues, "columns")
    ):
        cols, _ = _extract_columns(pvalues)  # type: ignore[arg-type]
        resolved_p_col = _find_column(cols, p_col, ["pvalue", "p_value", "p", "P", "pval", "padj"], "p-value")
        assert resolved_p_col is not None
        raw_values = cols[resolved_p_col]
    elif isinstance(pvalues, (str, bytes)):
        raise TypeError("pvalues must be a sequence of p-values or tabular data")
    else:
        seq = list(pvalues)
        if seq and isinstance(seq[0], Mapping):
            cols, _ = _extract_columns(seq)
            resolved_p_col = _find_column(cols, p_col, ["pvalue", "p_value", "p", "P", "pval", "padj"], "p-value")
            assert resolved_p_col is not None
            raw_values = cols[resolved_p_col]
        else:
            raw_values = seq

    total_n = len(raw_values)
    if total_n == 0:
        raise ValueError("pvalues must not be empty")

    eval_p_list: list[float] = []
    na_excluded_n = 0
    for val in raw_values:
        parsed = _parse_optional_float(val, "pvalues")
        if parsed is None:
            na_excluded_n += 1
            continue
        _validate_probability(parsed, "pvalues")
        eval_p_list.append(parsed)

    evaluable_n = len(eval_p_list)
    if evaluable_n == 0:
        raise ValueError("No evaluable p-values remain after excluding NA values")

    eval_p = np.asarray(eval_p_list, dtype=np.float64)
    zero_mask_raw = eval_p == 0.0
    zero_p_capped_n = int(np.sum(zero_mask_raw))
    pos_p = eval_p[~zero_mask_raw]
    effective_cap = _resolve_p_zero_cap(pos_p.tolist(), p_zero_cap) if zero_p_capped_n > 0 else None

    lambda_gc = _compute_lambda_gc(eval_p)

    sort_order = np.argsort(eval_p, kind="mergesort")
    sorted_p = eval_p[sort_order]
    sorted_zero = sorted_p == 0.0
    sorted_p_plot = np.where(sorted_zero, effective_cap if effective_cap is not None else 1e-300, sorted_p)

    exp_p = (np.arange(1, evaluable_n + 1, dtype=np.float64) - 0.5) / float(evaluable_n)
    x_exp = -np.log10(exp_p)
    y_obs = -np.log10(sorted_p_plot)

    if show_ci:
        x_ci, y_lo, y_hi = _qq_ci_band(evaluable_n, float(ci_level))
        ax.fill_between(x_ci, y_lo, y_hi, color=ci_color, alpha=0.38, linewidth=0.0, zorder=1)

    max_exp = float(np.max(x_exp))
    ax.plot(
        [0.0, max_exp],
        [0.0, max_exp],
        color=PALETTE["red_strong"],
        linestyle="--",
        linewidth=1.1,
        zorder=2,
    )

    should_rasterize = evaluable_n > rasterize_threshold
    uncapped = ~sorted_zero
    if np.any(uncapped):
        sc = ax.scatter(
            x_exp[uncapped],
            y_obs[uncapped],
            s=point_size,
            c=color,
            alpha=alpha_points,
            edgecolors="none",
            zorder=3,
        )
        if should_rasterize:
            sc.set_rasterized(True)

    if np.any(sorted_zero):
        sc_zero = ax.scatter(
            x_exp[sorted_zero],
            y_obs[sorted_zero],
            s=point_size * 1.5,
            c=PALETTE["red_strong"],
            marker="^",
            edgecolors=PALETTE["gray_deep"],
            linewidths=0.6,
            zorder=4,
        )
        if int(np.sum(sorted_zero)) > rasterize_threshold:
            sc_zero.set_rasterized(True)

    if show_lambda_gc:
        ax.text(
            0.05,
            0.94,
            r"$\lambda_{\mathrm{GC}}$" + f" = {lambda_gc:.3f}",
            transform=ax.transAxes,
            ha="left",
            va="top",
            color=PALETTE["gray_deep"],
            zorder=5,
        )

    max_y = max(float(np.max(y_obs)), max_exp, 1.0)
    ax.set_xlim(left=0.0, right=max_exp * 1.05)
    ax.set_ylim(bottom=0.0, top=max_y * 1.08)
    ax.set_xlabel(xlabel)
    ax.set_ylabel(ylabel)
    if title:
        ax.set_title(title)

    return {
        "lambda_gc": lambda_gc,
        "total_n": total_n,
        "evaluable_n": evaluable_n,
        "na_excluded_n": na_excluded_n,
        "excluded_na_n": na_excluded_n,
        "zero_p_capped_n": zero_p_capped_n,
        "p_zero_count": zero_p_capped_n,
        "p_zero_cap": effective_cap,
        "rasterized": should_rasterize,
    }


# ---------------------------------------------------------------------------
# Feature #43: PCA & Scree Explained Variance Plots
# ---------------------------------------------------------------------------


def _normalize_variance_explained(
    variance_explained: Sequence[float],
) -> tuple[np.ndarray, np.ndarray]:
    """Return (ratio_array, pct_array) from variance ratios in [0,1] or percentages in [0,100]."""

    vals: list[float] = []
    for item in variance_explained:
        if isinstance(item, bool):
            raise TypeError("variance_explained must contain finite non-negative numbers, not bool")
        v = float(item)
        if not math.isfinite(v) or v < 0.0:
            raise ValueError(f"variance_explained entries must be finite and non-negative, got {item!r}")
        vals.append(v)
    if not vals:
        raise ValueError("variance_explained must not be empty")

    arr = np.asarray(vals, dtype=np.float64)
    if float(np.max(arr)) > 1.0 + 1e-9 or float(np.sum(arr)) > 1.5:
        pct = arr
        ratio = arr / 100.0
    else:
        ratio = arr
        pct = arr * 100.0
    return ratio, pct


def make_scree_plot(
    ax: Axes,
    variance_explained: Sequence[float],
    *,
    max_components: int = 10,
    show_cumulative: bool = True,
    bar_color: str = PALETTE["blue_main"],
    line_color: str = PALETTE["red_strong"],
    xlabel: str = "Principal component",
    ylabel: str = "Variance explained (%)",
    title: str | None = None,
) -> dict[str, Any]:
    """Render a PCA scree plot of per-component and cumulative percent variance explained."""

    if isinstance(max_components, bool) or not isinstance(max_components, int) or max_components < 1:
        raise ValueError(f"max_components must be a positive integer, got {max_components!r}")

    ratio, pct = _normalize_variance_explained(variance_explained)
    k = min(len(pct), max_components)
    pct_k = pct[:k]
    cum_k = np.cumsum(pct_k)
    xs = np.arange(1, k + 1, dtype=np.float64)

    ax.bar(
        xs,
        pct_k,
        width=0.65,
        color=bar_color,
        alpha=0.85,
        edgecolor="none",
        label="Individual",
        zorder=2,
    )
    if show_cumulative:
        ax.plot(
            xs,
            cum_k,
            color=line_color,
            marker="o",
            markersize=4.0,
            linewidth=1.4,
            label="Cumulative",
            zorder=3,
        )

    ax.set_xticks(xs)
    ax.set_xticklabels([f"PC{i}" for i in range(1, k + 1)])
    top_y = max(float(np.max(cum_k if show_cumulative else pct_k)) * 1.12, 10.0)
    ax.set_ylim(0.0, min(105.0, top_y) if show_cumulative else top_y)
    ax.set_xlabel(xlabel)
    ax.set_ylabel(ylabel)
    if title:
        ax.set_title(title)
    if show_cumulative:
        ax.legend(frameon=False, loc="best")

    return {
        "n_components": k,
        "variance_explained_ratio": ratio[:k].tolist(),
        "variance_explained_pct": pct_k.tolist(),
        "cumulative_pct": cum_k.tolist(),
    }


def _draw_covariance_ellipse(
    ax: Axes,
    x: np.ndarray,
    y: np.ndarray,
    *,
    color: str,
    ci_scale: float = math.sqrt(5.991464547107979),
) -> bool:
    """Draw a 95% confidence covariance ellipse when group has >= 3 non-collinear points."""

    if len(x) < 3:
        return False
    cov = np.cov(x, y)
    if not np.all(np.isfinite(cov)):
        return False
    eigvals, eigvecs = np.linalg.eigh(cov)
    if np.any(eigvals <= 1e-12):
        return False
    order = np.argsort(eigvals)[::-1]
    eigvals = eigvals[order]
    eigvecs = eigvecs[:, order]
    angle_deg = float(math.degrees(math.atan2(eigvecs[1, 0], eigvecs[0, 0])))
    width = 2.0 * ci_scale * float(math.sqrt(eigvals[0]))
    height = 2.0 * ci_scale * float(math.sqrt(eigvals[1]))
    ellipse = Ellipse(
        xy=(float(np.mean(x)), float(np.mean(y))),
        width=width,
        height=height,
        angle=angle_deg,
        facecolor=color,
        edgecolor=color,
        alpha=0.14,
        linewidth=1.1,
        zorder=1,
    )
    ax.add_patch(ellipse)
    outline = Ellipse(
        xy=(float(np.mean(x)), float(np.mean(y))),
        width=width,
        height=height,
        angle=angle_deg,
        facecolor="none",
        edgecolor=color,
        alpha=0.75,
        linewidth=1.1,
        linestyle="--",
        zorder=2,
    )
    ax.add_patch(outline)
    return True


def _parse_pca_input(
    data: Any,
    *,
    groups: Sequence[Any] | None,
    group_col: str | None,
    sample_col: str | None,
    pc_x: int,
    pc_y: int,
    variance_explained: Sequence[float] | None,
    center: bool,
    scale: bool,
) -> dict[str, Any]:
    """Extract or compute PCA scores and variance explained from raw matrix or precomputed tables."""

    is_tabular = isinstance(data, Mapping) or (
        hasattr(data, "to_dict") and hasattr(data, "columns")
    ) or (
        isinstance(data, Sequence)
        and not isinstance(data, (str, bytes, np.ndarray))
        and len(data) > 0
        and isinstance(data[0], Mapping)
    )

    resolved_groups: list[str] | None = None
    sample_labels: list[str] | None = None

    if is_tabular:
        cols, n_samples = _extract_columns(data)
        resolved_group_col = _find_column(
            cols, group_col, ["group", "condition", "cluster", "cohort", "arm", "class", "type"], "group", required=False
        )
        resolved_sample_col = _find_column(
            cols, sample_col, ["sample", "sample_id", "id", "name", "label"], "sample", required=False
        )
        if groups is not None:
            resolved_groups = [str(g) for g in groups]
        elif resolved_group_col is not None:
            resolved_groups = [
                "NA" if _is_missing_label(v) else str(v) for v in cols[resolved_group_col]
            ]
        if resolved_sample_col is not None:
            sample_labels = [
                "" if _is_missing_label(v) else str(v) for v in cols[resolved_sample_col]
            ]

        pc_x_name = f"PC{pc_x}"
        pc_y_name = f"PC{pc_y}"
        pc_x_match = _find_column(cols, None, [pc_x_name, pc_x_name.lower()], "PCx", required=False)
        pc_y_match = _find_column(cols, None, [pc_y_name, pc_y_name.lower()], "PCy", required=False)

        if pc_x_match is not None and pc_y_match is not None:
            x_vals = np.asarray(
                [_parse_optional_float(v, pc_x_match) for v in cols[pc_x_match]], dtype=np.float64
            )
            y_vals = np.asarray(
                [_parse_optional_float(v, pc_y_match) for v in cols[pc_y_match]], dtype=np.float64
            )
            if not (np.all(np.isfinite(x_vals)) and np.all(np.isfinite(y_vals))):
                raise ValueError("Precomputed PC coordinates contain missing or non-finite values")
            ratio_arr, pct_arr = (
                _normalize_variance_explained(variance_explained)
                if variance_explained is not None
                else (None, None)
            )
            return {
                "x": x_vals,
                "y": y_vals,
                "n_samples": n_samples,
                "n_features": None,
                "evr": ratio_arr,
                "evp": pct_arr,
                "groups": resolved_groups,
                "sample_labels": sample_labels,
                "precomputed": True,
            }

        # Otherwise treat remaining numeric columns as raw feature matrix
        exclude_cols = {c for c in (resolved_group_col, resolved_sample_col) if c is not None}
        feature_cols: list[str] = []
        feature_arrays: list[list[float]] = []
        for col_name, col_vals in cols.items():
            if col_name in exclude_cols:
                continue
            parsed_col: list[float] = []
            is_numeric = True
            for val in col_vals:
                try:
                    num = _parse_optional_float(val, col_name)
                except (ValueError, TypeError):
                    is_numeric = False
                    break
                if num is None:
                    raise ValueError(f"Missing value in PCA feature column {col_name!r}")
                parsed_col.append(num)
            if is_numeric:
                feature_cols.append(col_name)
                feature_arrays.append(parsed_col)
        if len(feature_cols) < 2:
            raise ValueError(
                f"PCA requires at least 2 numeric feature columns (or PC{pc_x}/PC{pc_y}), found {feature_cols}"
            )
        matrix = np.column_stack([np.asarray(col, dtype=np.float64) for col in feature_arrays])
    else:
        matrix = np.asarray(data, dtype=np.float64)
        if matrix.ndim != 2:
            raise ValueError(f"Raw PCA matrix must be 2-dimensional, got shape {matrix.shape}")
        if not np.all(np.isfinite(matrix)):
            raise ValueError("Raw PCA matrix contains NaN or non-finite values")
        if groups is not None:
            resolved_groups = [str(g) for g in groups]

    n_samples, n_features = matrix.shape
    if n_samples < 2 or n_features < 2:
        raise ValueError(f"PCA requires at least 2 samples and 2 features, got {matrix.shape}")
    if resolved_groups is not None and len(resolved_groups) != n_samples:
        raise ValueError(
            f"groups length ({len(resolved_groups)}) does not match number of samples ({n_samples})"
        )

    work = matrix.copy()
    if center:
        work = work - np.mean(work, axis=0, keepdims=True)
    if scale:
        stds = np.std(work, axis=0, ddof=1, keepdims=True)
        stds = np.where(stds > 0.0, stds, 1.0)
        work = work / stds

    u, s, _vt = np.linalg.svd(work, full_matrices=False)
    total_var = float(np.sum(s ** 2))
    if not math.isfinite(total_var) or total_var <= 0.0:
        raise ValueError("PCA input matrix has zero variance")
    evr = (s ** 2) / total_var
    scores = u * s

    n_components = scores.shape[1]
    if pc_x < 1 or pc_y < 1 or pc_x > n_components or pc_y > n_components:
        raise ValueError(
            f"Requested components (PC{pc_x}, PC{pc_y}) exceed available components ({n_components})"
        )

    return {
        "x": scores[:, pc_x - 1],
        "y": scores[:, pc_y - 1],
        "n_samples": n_samples,
        "n_features": n_features,
        "evr": evr,
        "evp": evr * 100.0,
        "groups": resolved_groups,
        "sample_labels": sample_labels,
        "precomputed": False,
    }


def make_pca_plot(
    target: AxesTarget,
    data: Any,
    *,
    groups: Sequence[Any] | None = None,
    group_col: str | None = None,
    sample_col: str | None = None,
    variance_explained: Sequence[float] | None = None,
    pc_x: int = 1,
    pc_y: int = 2,
    center: bool = True,
    scale: bool = False,
    show_scree: bool = False,
    show_ellipses: bool = False,
    scree_max_components: int = 10,
    scree_width_ratios: Sequence[float] = (1.6, 1.0),
    scree_wspace: float = 0.35,
    colors: Sequence[str] | None = None,
    point_size: float = 42.0,
    alpha_points: float = 0.85,
    xlabel: str | None = None,
    ylabel: str | None = None,
    title: str | None = None,
    show_legend: bool = True,
) -> dict[str, Any]:
    """Render a PCA scatter plot (and optional Fignimble-safe scree panel via ``subdivide_axes``).

    Accepts precomputed ``PC1``/``PC2`` coordinates or a raw sample-by-feature
    matrix (centered NumPy SVD by default, with centering/scaling provenance
    explicitly recorded).
    """

    parsed = _parse_pca_input(
        data,
        groups=groups,
        group_col=group_col,
        sample_col=sample_col,
        pc_x=pc_x,
        pc_y=pc_y,
        variance_explained=variance_explained,
        center=center,
        scale=scale,
    )

    if show_scree and parsed["evr"] is None:
        raise ValueError("variance_explained is required when show_scree=True with precomputed PC scores")

    ax_scree: Axes | None = None
    if show_scree:
        ax_pca, ax_scree = subdivide_axes(
            target,
            1,
            2,
            width_ratios=scree_width_ratios,
            wspace=scree_wspace,
        )
    elif isinstance(target, Axes):
        ax_pca = target
    else:
        (ax_pca,) = subdivide_axes(target, 1, 1)

    x_vals: np.ndarray = parsed["x"]
    y_vals: np.ndarray = parsed["y"]
    resolved_groups: list[str] | None = parsed["groups"]
    color_list = _resolve_colors(colors)
    markers = ("o", "s", "^", "D", "v", "P", "X")

    unique_groups: list[str] = []
    if resolved_groups is not None:
        unique_groups = list(dict.fromkeys(resolved_groups))
        for idx, grp in enumerate(unique_groups):
            mask = np.array([g == grp for g in resolved_groups], dtype=bool)
            col = color_list[idx % len(color_list)]
            ax_pca.scatter(
                x_vals[mask],
                y_vals[mask],
                s=point_size,
                c=col,
                marker=markers[idx % len(markers)],
                alpha=alpha_points,
                edgecolors="white",
                linewidths=0.6,
                label=grp,
                zorder=3,
            )
            if show_ellipses:
                _draw_covariance_ellipse(ax_pca, x_vals[mask], y_vals[mask], color=col)
        if show_legend and unique_groups:
            ax_pca.legend(frameon=False, loc="best")
    else:
        ax_pca.scatter(
            x_vals,
            y_vals,
            s=point_size,
            c=color_list[0],
            alpha=alpha_points,
            edgecolors="white",
            linewidths=0.6,
            zorder=3,
        )

    ax_pca.axhline(0.0, color=PALETTE["neutral"], linestyle=":", linewidth=0.8, zorder=0)
    ax_pca.axvline(0.0, color=PALETTE["neutral"], linestyle=":", linewidth=0.8, zorder=0)

    evp: np.ndarray | None = parsed["evp"]
    evr: np.ndarray | None = parsed["evr"]
    if xlabel is not None:
        ax_pca.set_xlabel(xlabel)
    elif evp is not None and len(evp) >= pc_x:
        ax_pca.set_xlabel(f"PC{pc_x} ({float(evp[pc_x - 1]):.1f}%)")
    else:
        ax_pca.set_xlabel(f"PC{pc_x}")

    if ylabel is not None:
        ax_pca.set_ylabel(ylabel)
    elif evp is not None and len(evp) >= pc_y:
        ax_pca.set_ylabel(f"PC{pc_y} ({float(evp[pc_y - 1]):.1f}%)")
    else:
        ax_pca.set_ylabel(f"PC{pc_y}")

    if title:
        ax_pca.set_title(title)

    scree_meta: dict[str, Any] | None = None
    if ax_scree is not None and evr is not None:
        scree_meta = make_scree_plot(
            ax_scree,
            evr.tolist(),
            max_components=scree_max_components,
        )

    return {
        "axes": (ax_pca, ax_scree) if ax_scree is not None else (ax_pca,),
        "n_samples": parsed["n_samples"],
        "n_features": parsed["n_features"],
        "n_components": len(evr) if evr is not None else 2,
        "variance_explained_ratio": evr.tolist() if evr is not None else None,
        "variance_explained_pct": evp.tolist() if evp is not None else None,
        "pc_x": pc_x,
        "pc_y": pc_y,
        "centered": center if not parsed["precomputed"] else None,
        "scaled": scale if not parsed["precomputed"] else None,
        "precomputed": parsed["precomputed"],
        "groups": unique_groups,
        "scree": scree_meta,
    }


# ---------------------------------------------------------------------------
# Feature #44: Mutational Spectrum (SBS96)
# ---------------------------------------------------------------------------


def _parse_sbs96_input(
    data: Mapping[str, Any] | Sequence[Mapping[str, Any]],
    *,
    channel_col: str | None = None,
    value_col: str | None = None,
) -> dict[str, float | None]:
    """Parse SBS96 counts from a channel->value mapping, tidy rows, or columnar dict."""

    if isinstance(data, Mapping):
        if not data:
            raise ValueError("SBS96 spectrum input mapping must not be empty")
        is_columnar = all(
            isinstance(v, (Sequence, np.ndarray)) and not isinstance(v, (str, bytes))
            for v in data.values()
        )
        if not is_columnar:
            parsed: dict[str, float | None] = {}
            for raw_k, raw_v in data.items():
                ch = str(raw_k).strip()
                if ch not in _SBS96_CHANNEL_SET:
                    raise ValueError(f"Unknown SBS96 trinucleotide channel {ch!r}")
                val = _parse_optional_float(raw_v, ch)
                if val is not None and val < 0.0:
                    raise ValueError(f"Negative count/frequency {val!r} for SBS96 channel {ch!r}")
                parsed[ch] = val
            return parsed

    cols, total_n = _extract_columns(data)
    resolved_ch_col = _find_column(
        cols,
        channel_col,
        ["channel", "context", "trinucleotide", "mutation", "sbs96", "substitution"],
        "SBS96 channel",
    )
    resolved_val_col = _find_column(
        cols,
        value_col,
        ["count", "counts", "value", "frequency", "freq", "n", "mutations"],
        "SBS96 value",
    )
    assert resolved_ch_col is not None and resolved_val_col is not None

    parsed_rows: dict[str, float | None] = {}
    for idx in range(total_n):
        ch_raw = cols[resolved_ch_col][idx]
        if _is_missing_label(ch_raw):
            raise ValueError(f"Missing SBS96 channel name at row {idx}")
        ch = str(ch_raw).strip()
        if ch not in _SBS96_CHANNEL_SET:
            raise ValueError(f"Unknown SBS96 trinucleotide channel {ch!r}")
        if ch in parsed_rows:
            raise ValueError(f"Duplicate SBS96 channel {ch!r} in input data")
        val = _parse_optional_float(cols[resolved_val_col][idx], f"{resolved_val_col}[{ch}]")
        if val is not None and val < 0.0:
            raise ValueError(f"Negative count/frequency {val!r} for SBS96 channel {ch!r}")
        parsed_rows[ch] = val
    return parsed_rows


def make_mutational_spectrum(
    ax: Axes,
    data: Mapping[str, Any] | Sequence[Mapping[str, Any]],
    *,
    mode: str = "counts",
    normalize: bool | None = None,
    channel_col: str | None = None,
    value_col: str | None = None,
    allow_missing: bool = False,
    class_colors: Mapping[str, str] | None = None,
    xlabel: str | None = None,
    ylabel: str | None = None,
    title: str | None = None,
) -> dict[str, Any]:
    """Render a canonical 96-channel SBS trinucleotide mutational spectrum across 6 pyrimidine classes.

    Distinguishes missing channels (raises ``ValueError`` unless ``allow_missing=True``)
    from explicit zero counts (recorded in ``zero_channels``).
    """

    effective_mode = mode.strip().casefold()
    if normalize is not None:
        effective_mode = "frequency" if normalize else "counts"
    if effective_mode not in {"counts", "frequency"}:
        raise ValueError(f"mode must be 'counts' or 'frequency', got {mode!r}")

    channel_map = _parse_sbs96_input(data, channel_col=channel_col, value_col=value_col)

    missing_channels = [
        ch for ch in SBS96_CHANNELS if ch not in channel_map or channel_map[ch] is None
    ]
    warnings_list: list[str] = []
    if missing_channels:
        preview = ", ".join(missing_channels[:5])
        suffix = "..." if len(missing_channels) > 5 else ""
        msg = (
            f"SBS96 spectrum is missing {len(missing_channels)} of 96 canonical channel(s): "
            f"{preview}{suffix} (never silently zero-fill missing channels)"
        )
        if not allow_missing:
            raise ValueError(msg)
        warnings_list.append(msg)

    raw_counts = np.array(
        [0.0 if (ch not in channel_map or channel_map[ch] is None) else float(channel_map[ch]) for ch in SBS96_CHANNELS],
        dtype=np.float64,
    )
    zero_channels = [
        ch for ch in SBS96_CHANNELS if ch in channel_map and channel_map[ch] is not None and float(channel_map[ch]) == 0.0
    ]
    total_count = float(np.sum(raw_counts))

    if effective_mode == "frequency":
        if total_count <= 0.0:
            raise ValueError("Cannot normalize SBS96 spectrum to frequency when total count is 0")
        values = raw_counts / total_count
    else:
        values = raw_counts

    color_map = dict(SBS96_CLASS_COLORS)
    if class_colors:
        color_map.update(class_colors)

    bar_colors = [
        color_map[sub]
        for sub in SBS96_CLASSES
        for _ in range(16)
    ]

    x_positions = np.arange(96, dtype=np.float64)
    ax.bar(
        x_positions,
        values,
        width=0.78,
        color=bar_colors,
        edgecolor="none",
        zorder=2,
    )

    # Top COSMIC-style 6-class header bands (width=15.6 >= 2.0 so distinct from 96 narrow bars)
    header_transform = blended_transform_factory(ax.transData, ax.transAxes)
    for cls_idx, sub_cls in enumerate(SBS96_CLASSES):
        start_x = cls_idx * 16.0 - 0.3
        band = Rectangle(
            (start_x, 1.01),
            15.6,
            0.09,
            transform=header_transform,
            facecolor=color_map[sub_cls],
            edgecolor="none",
            clip_on=False,
            zorder=3,
        )
        ax.add_patch(band)
        ax.text(
            cls_idx * 16.0 + 7.5,
            1.055,
            sub_cls,
            transform=header_transform,
            ha="center",
            va="center",
            fontsize=8.0,
            fontweight="bold",
            color="white" if sub_cls != "T>A" else PALETTE["gray_deep"],
            clip_on=False,
            zorder=4,
        )
        if cls_idx > 0:
            ax.axvline(cls_idx * 16.0 - 0.5, color=PALETTE["neutral"], linestyle="-", linewidth=0.7, zorder=1)

    ax.set_xlim(-0.8, 95.8)
    max_val = float(np.max(values)) if len(values) > 0 else 1.0
    ax.set_ylim(0.0, max(max_val * 1.15, 1e-6))

    # Clean non-overlapping 6-class center ticks along x-axis
    ax.set_xticks([cls_idx * 16.0 + 7.5 for cls_idx in range(6)])
    ax.set_xticklabels(list(SBS96_CLASSES))
    ax.tick_params(axis="x", length=0)

    ax.set_xlabel(xlabel or "Trinucleotide substitution class (96 SBS channels)")
    default_ylabel = "Relative frequency" if effective_mode == "frequency" else "Substitution count"
    ax.set_ylabel(ylabel or default_ylabel)
    if title:
        ax.set_title(title, pad=18)

    return {
        "mode": effective_mode,
        "channels": list(SBS96_CHANNELS),
        "values": values.tolist(),
        "total_count": total_count,
        "zero_channels": zero_channels,
        "missing_channels": missing_channels,
        "missing_n": len(missing_channels),
        "warnings": warnings_list,
    }


# ---------------------------------------------------------------------------
# Feature #46: Enrichment Dot Plot
# ---------------------------------------------------------------------------


def make_enrichment_dotplot(
    ax: Axes,
    data: Sequence[Mapping[str, Any]] | Mapping[str, Sequence[Any]],
    *,
    term_col: str | None = None,
    x_col: str | None = None,
    size_col: str | None = None,
    p_col: str | None = None,
    top_n: int = 20,
    p_zero_cap: float | None = None,
    cmap: str = "viridis",
    size_range: tuple[float, float] = (35.0, 240.0),
    max_label_chars: int = 45,
    sort_by: str = "padj",
    xlabel: str | None = None,
    ylabel: str | None = None,
    title: str | None = None,
    colorbar_label: str | None = None,
) -> dict[str, Any]:
    """Render a pathway / GO / GSEA enrichment dot plot with size legend and finite ``padj`` colorbar."""

    if isinstance(top_n, bool) or not isinstance(top_n, int) or top_n < 1:
        raise ValueError(f"top_n must be a positive integer, got {top_n!r}")
    if len(size_range) != 2 or size_range[0] <= 0.0 or size_range[1] < size_range[0]:
        raise ValueError(f"size_range must be (min_s, max_s) with 0 < min_s <= max_s, got {size_range!r}")

    columns, total_n = _extract_columns(data)
    resolved_term_col = _find_column(
        columns,
        term_col,
        ["term", "pathway", "description", "geneset", "go_term", "name", "id"],
        "pathway/term",
    )
    resolved_x_col = _find_column(
        columns,
        x_col,
        ["gene_ratio", "ratio", "GeneRatio", "NES", "nes", "enrichment_score", "fold_enrichment", "score"],
        "ratio/NES",
    )
    resolved_size_col = _find_column(
        columns,
        size_col,
        ["count", "Count", "size", "gene_count", "n_genes", "set_size", "overlap"],
        "gene count/size",
    )
    resolved_p_col = _find_column(
        columns,
        p_col,
        ["padj", "p_adj", "p.adjust", "FDR", "fdr", "qvalue", "q_value", "adj_p", "pvalue", "p"],
        "adjusted p-value",
    )
    assert (
        resolved_term_col is not None
        and resolved_x_col is not None
        and resolved_size_col is not None
        and resolved_p_col is not None
    )

    records: list[dict[str, Any]] = []
    na_excluded_n = 0
    positive_p: list[float] = []
    zero_padj_capped_n = 0

    for idx in range(total_n):
        term_raw = columns[resolved_term_col][idx]
        x_v = _parse_optional_float(columns[resolved_x_col][idx], resolved_x_col)
        c_v = _parse_optional_float(columns[resolved_size_col][idx], resolved_size_col)
        p_v = _parse_optional_float(columns[resolved_p_col][idx], resolved_p_col)
        if _is_missing_label(term_raw) or x_v is None or c_v is None or p_v is None:
            na_excluded_n += 1
            continue
        if c_v <= 0.0:
            raise ValueError(
                f"Enrichment count/size must be strictly positive (> 0), got {c_v!r} for term {term_raw!r}"
            )
        _validate_probability(p_v, resolved_p_col)
        if p_v == 0.0:
            zero_padj_capped_n += 1
        else:
            positive_p.append(p_v)
        records.append(
            {
                "term": str(term_raw).strip(),
                "x": x_v,
                "count": c_v,
                "padj": p_v,
            }
        )

    evaluable_n = len(records)
    if evaluable_n == 0:
        raise ValueError("No evaluable enrichment rows remain after excluding NA values")

    effective_cap = _resolve_p_zero_cap(positive_p, p_zero_cap) if zero_padj_capped_n > 0 else None

    sort_key = sort_by.strip().casefold()
    if sort_key in {"padj", "p", "fdr", "qvalue"}:
        records.sort(key=lambda r: (r["padj"], -abs(r["x"]), -r["count"], r["term"]))
    elif sort_key in {"x", "ratio", "gene_ratio", "nes"}:
        records.sort(key=lambda r: (-r["x"], r["padj"], -r["count"], r["term"]))
    elif sort_key in {"count", "size"}:
        records.sort(key=lambda r: (-r["count"], r["padj"], r["term"]))
    else:
        raise ValueError(f"Unsupported sort_by={sort_by!r}; expected 'padj', 'x', or 'count'")

    selected = records[:top_n]
    n_plot = len(selected)

    x_arr = np.asarray([r["x"] for r in selected], dtype=np.float64)
    c_arr = np.asarray([r["count"] for r in selected], dtype=np.float64)
    p_arr = np.asarray([r["padj"] for r in selected], dtype=np.float64)
    p_plot = np.where(p_arr == 0.0, effective_cap if effective_cap is not None else 1e-300, p_arr)
    color_vals = -np.log10(p_plot)

    s_min, s_max = float(size_range[0]), float(size_range[1])
    c_min, c_max = float(np.min(c_arr)), float(np.max(c_arr))
    if c_max > c_min:
        sizes = s_min + ((c_arr - c_min) / (c_max - c_min)) * (s_max - s_min)
    else:
        sizes = np.full(n_plot, 0.5 * (s_min + s_max), dtype=np.float64)

    v_min, v_max = float(np.min(color_vals)), float(np.max(color_vals))
    if v_max <= v_min:
        v_min = max(0.0, v_min - 0.5)
        v_max = v_min + 1.0
    norm = Normalize(vmin=v_min, vmax=v_max)

    # Display highest-ranked term at the top of the y-axis
    y_pos = np.arange(n_plot, dtype=np.float64)[::-1]
    displayed_terms = [_truncate_label(r["term"], max_label_chars) for r in selected]

    sc = ax.scatter(
        x_arr,
        y_pos,
        s=sizes,
        c=color_vals,
        cmap=cmap,
        norm=norm,
        edgecolors=PALETTE["gray_deep"],
        linewidths=0.5,
        zorder=3,
    )

    ax.set_yticks(y_pos)
    ax.set_yticklabels(displayed_terms)
    ax.set_ylim(-0.6, n_plot - 0.4)
    ax.grid(axis="x", linestyle=":", linewidth=0.6, color=PALETTE["neutral"], zorder=0)

    default_xlabel = "NES" if resolved_x_col.casefold() == "nes" else "Gene ratio"
    ax.set_xlabel(xlabel or default_xlabel)
    if ylabel:
        ax.set_ylabel(ylabel)
    if title:
        ax.set_title(title)

    # Fignimble-safe colorbar via ax.figure.colorbar (never plt.colorbar)
    default_cbar_label = (
        f"-log10({resolved_p_col})\n(p=0 capped)"
        if zero_padj_capped_n > 0
        else f"-log10({resolved_p_col})"
    )
    cbar = ax.figure.colorbar(
        sc,
        ax=ax,
        pad=0.02,
        fraction=0.04,
        shrink=0.62,
        aspect=18,
    )
    cbar.set_label(colorbar_label or default_cbar_label, fontsize=9, labelpad=4)
    cbar.ax.tick_params(labelsize=8)

    # Gene-count size legend using Line2D handles (adds zero extra PathCollections)
    if c_max > c_min:
        rep_counts = sorted({int(round(c_min)), int(round(0.5 * (c_min + c_max))), int(round(c_max))})
    else:
        rep_counts = [int(round(c_min))]
    legend_handles: list[Line2D] = []
    for cnt in rep_counts:
        if c_max > c_min:
            s_val = s_min + ((cnt - c_min) / (c_max - c_min)) * (s_max - s_min)
        else:
            s_val = 0.5 * (s_min + s_max)
        legend_handles.append(
            Line2D(
                [0],
                [0],
                marker="o",
                linestyle="none",
                markersize=math.sqrt(max(s_val, 1.0)),
                markerfacecolor=PALETTE["gray_mid"],
                markeredgecolor=PALETTE["gray_deep"],
                markeredgewidth=0.5,
                label=str(cnt),
            )
        )
    ax.legend(
        handles=legend_handles,
        title="Count",
        frameon=False,
        loc="lower right",
        labelspacing=0.8,
        handletextpad=0.6,
    )

    return {
        "term_col": resolved_term_col,
        "x_col": resolved_x_col,
        "size_col": resolved_size_col,
        "p_col": resolved_p_col,
        "total_n": total_n,
        "evaluable_n": evaluable_n,
        "plotted_n": n_plot,
        "na_excluded_n": na_excluded_n,
        "excluded_na_n": na_excluded_n,
        "zero_padj_capped_n": zero_padj_capped_n,
        "p_zero_count": zero_padj_capped_n,
        "p_zero_cap": effective_cap,
        "terms": displayed_terms,
    }


__all__ = [
    "DE_PRESETS",
    "SBS96_BASES",
    "SBS96_CHANNELS",
    "SBS96_CLASSES",
    "SBS96_CLASS_COLORS",
    "make_enrichment_dotplot",
    "make_ma_plot",
    "make_manhattan_plot",
    "make_mutational_spectrum",
    "make_pca_plot",
    "make_qq_plot",
    "make_scree_plot",
    "make_volcano_plot",
]
