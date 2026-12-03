"""Deterministic analytical oracles (O1-O12) and synthetic dataset factories for E2E tests.

All numerical constants in ORACLE_O1..ORACLE_O12 were independently computed from closed-form
mathematical definitions or published textbook references (e.g., Shrout & Fleiss 1979 Table 2)
without depending on scifig, scipy, statsmodels, or lifelines.

All synthetic dataset factories use explicit fixed seeds (numpy.random.default_rng) and write
canonical TSV/CSV/JSON files strictly inside caller-supplied temporary directories.
"""

from __future__ import annotations

import csv
import json
import math
from pathlib import Path
from typing import Any, Mapping, Sequence


# ---------------------------------------------------------------------------
# File I/O utilities
# ---------------------------------------------------------------------------


def write_tsv(
    path: Path,
    columns: Sequence[str],
    rows: Sequence[Sequence[Any]] | Sequence[Mapping[str, Any]],
) -> Path:
    """Write a UTF-8 tab-separated table with header `columns`."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, delimiter="\t", lineterminator="\n")
        writer.writerow(list(columns))
        for row in rows:
            if isinstance(row, Mapping):
                writer.writerow([_format_cell(row.get(col, "")) for col in columns])
            else:
                writer.writerow([_format_cell(val) for val in row])
    return path


def write_csv(
    path: Path,
    columns: Sequence[str],
    rows: Sequence[Sequence[Any]] | Sequence[Mapping[str, Any]],
) -> Path:
    """Write a UTF-8 comma-separated table with header `columns`."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, delimiter=",", lineterminator="\n")
        writer.writerow(list(columns))
        for row in rows:
            if isinstance(row, Mapping):
                writer.writerow([_format_cell(row.get(col, "")) for col in columns])
            else:
                writer.writerow([_format_cell(val) for val in row])
    return path


def write_json(path: Path, payload: Any) -> Path:
    """Write deterministic UTF-8 JSON."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return path


def _format_cell(value: Any) -> str:
    if value is None:
        return "NA"
    if isinstance(value, float) and math.isnan(value):
        return "NA"
    return str(value)


def canonical_sbs96_channels() -> list[str]:
    """Return the canonical 96 SBS trinucleotide channels in standard 6-class pyrimidine order."""
    bases = ("A", "C", "G", "T")
    substitutions = ("C>A", "C>G", "C>T", "T>A", "T>C", "T>G")
    channels: list[str] = []
    for sub in substitutions:
        for left in bases:
            for right in bases:
                channels.append(f"{left}[{sub}]{right}")
    return channels


# ---------------------------------------------------------------------------
# Pre-Verified Independent Analytical & Textbook Oracles (O1-O12)
# ---------------------------------------------------------------------------

ORACLE_O1_DESCRIPTIVE: dict[str, Any] = {
    "values": [10.0, 12.0, 14.0, 16.0, 18.0],
    "values_with_na": [10.0, 12.0, 14.0, 16.0, 18.0, float("nan")],
    "n": 5,
    "missing_n": 1,
    "mean": 14.0,
    "median": 14.0,
    "sd": 3.1622776602,
    "sem": 1.4142135624,
    "q1": 12.0,
    "q3": 16.0,
    "iqr": 4.0,
    "min": 10.0,
    "max": 18.0,
    "ci95": (10.0735136770, 17.9264863230),
    "proportion": {
        "events": 15,
        "total": 20,
        "p_hat": 0.75,
        "wilson_ci95": (0.5312991224, 0.8881382986),
        "clopper_pearson_ci95": (0.5089541283, 0.9134285309),
    },
}

ORACLE_O2_INDEPENDENT: dict[str, Any] = {
    "group_a": [2.0, 4.0, 6.0, 8.0, 10.0],
    "group_b": [10.0, 12.0, 14.0, 16.0, 18.0, 20.0],
    "n1": 5,
    "n2": 6,
    "pooled_sd": 3.4960294939,
    "student_t_abs": 4.2513974368,
    "student_df": 9.0,
    "student_p": 0.0021380646,
    "welch_t_abs": 4.3234601527,
    "welch_df": 8.9893617021,
    "welch_p": 0.0019287344,
    "mwu_u_pair": (0.5, 29.5),
    "mean_diff_abs": 9.0,
    "cohen_d_abs": 2.5743489910,
    "hedges_g_abs": 2.3536905060,
    "glass_delta_a_abs": 2.8460498942,
    "glass_delta_b_abs": 2.4053511772,
    "hodges_lehmann_abs": 9.0,
    "cliffs_delta_abs": 29.0 / 30.0,
}

ORACLE_O3_PAIRED: dict[str, Any] = {
    "subjects": ["S1", "S2", "S3", "S4", "S5", "S6"],
    "pre": [10.0, 12.0, 14.0, 15.0, 18.0, 20.0],
    "post": [13.0, 16.0, 17.0, 20.0, 22.0, 26.0],
    "n_pairs": 6,
    "mean_diff_abs": 4.1666666667,
    "sd_diff": 1.1690451945,
    "paired_t_abs": 8.7303786971,
    "df": 5.0,
    "paired_p": 0.0003265488,
    "cohen_dz_abs": 3.5641621782,
    # Tie-free Wilcoxon signed-rank fixture: diffs = [1, 2, 3, 4, 5, 6]
    "tiefree_subjects": ["P1", "P2", "P3", "P4", "P5", "P6"],
    "tiefree_pre": [10.0, 10.0, 10.0, 10.0, 10.0, 10.0],
    "tiefree_post": [11.0, 12.0, 13.0, 14.0, 15.0, 16.0],
    "wilcoxon_w_plus": 21.0,
    "wilcoxon_exact_p": 0.03125,
}

ORACLE_O4_OMNIBUS_POSTHOC: dict[str, Any] = {
    "anova": {
        "groups": {
            "Ctrl": [1.0, 2.0, 3.0, 4.0],
            "Low": [3.0, 4.0, 5.0, 6.0],
            "High": [7.0, 8.0, 9.0, 10.0],
        },
        "f_stat": 22.4,
        "df1": 2.0,
        "df2": 9.0,
        "p_raw": 0.0003203104,
        "eta_squared": 0.8327137546,
        "omega_squared": 0.7810218978,
    },
    # Exact tie-corrected Kruskal-Wallis on `anova["groups"]` (N=12, k=3, ties at 3 & 4 -> sum(t^3-t)=12)
    "kruskal": {
        "h_stat": 8.8309859155,
        "df": 2.0,
        "p_raw": 0.0120885935,
        "epsilon_squared": 0.7589984351,       # Tomczak & Tomczak (H - k + 1) / (N - k)
        "epsilon_squared_king": 0.8028169014,  # Breslow / King & Minium H / (N - 1)
    },
    "welch_anova": {
        "groups": {
            "W1": [1.0, 2.0, 3.0, 4.0],
            "W2": [10.0, 11.0, 12.0, 13.0],
            "W3": [5.0, 15.0, 25.0, 35.0],
        },
        "f_stat": 45.0101618814,
        "df1": 2.0,
        "df2": 5.3509486441,
    },
    "dunn_tied": {
        "groups": {
            "G1": [1.0, 2.0, 2.0, 3.0],
            "G2": [2.0, 4.0, 4.0, 5.0],
            "G3": [6.0, 7.0, 7.0, 8.0],
        },
        # Tie groups t = [3, 2, 2], sum(t^3 - t) = 36, sigma^2 = 12.7272727273
        "pairs": {
            ("G1", "G2"): {"z_abs": 1.1892374508, "p_raw": 0.2343462412, "p_holm": 0.2343462412},
            ("G1", "G3"): {"z_abs": 2.9730936269, "p_raw": 0.0029481451, "p_holm": 0.0088444353},
            ("G2", "G3"): {"z_abs": 1.7838561761, "p_raw": 0.0744470386, "p_holm": 0.1488940772},
        },
    },
    "friedman": {
        "subjects": ["S1", "S2", "S3", "S4", "S5", "S6"],
        "conditions": {
            "T1": [1.0, 2.0, 1.0, 2.0, 1.0, 2.0],
            "T2": [5.0, 6.0, 5.0, 6.0, 5.0, 6.0],
            "T3": [10.0, 11.0, 10.0, 11.0, 10.0, 11.0],
        },
        "chi2": 12.0,
        "df": 2.0,
        "kendalls_w": 1.0,
    },
}

ORACLE_O5_MULTITEST: dict[str, Any] = {
    "p_raw": [0.001, 0.01, 0.04, 0.20],
    "bonferroni": [0.004, 0.04, 0.16, 0.80],
    "holm": [0.004, 0.03, 0.08, 0.20],
    "fdr_bh": [0.004, 0.02, 0.0533333333, 0.20],
    "p_raw_nan": [0.01, float("nan"), 0.04],
    "bonferroni_nan": [0.02, float("nan"), 0.08],
    "holm_nan": [0.02, float("nan"), 0.04],
    "fdr_bh_nan": [0.02, float("nan"), 0.04],
}

ORACLE_O6_CATEGORICAL: dict[str, Any] = {
    "table_2x2": [[12, 3], [4, 11]],
    "odds_ratio": 11.0,
    "risk_ratio": 3.0,
    "risk_difference": 0.5333333333,
    "fisher_p": 0.0092205703,
    "chi2_uncorrected": 8.5714285714,
    "chi2_uncorrected_p": 0.0034147912,
    "chi2_yates": 6.5625,
    "chi2_yates_p": 0.0104149947,
    "cramers_v": 0.5345224838,
    "mcnemar_table": [[20, 14], [2, 24]],
    "mcnemar_exact_p": 0.0041809082,
    "mcnemar_chi2_cc": 7.5625,
}

ORACLE_O7_CORRELATION: dict[str, Any] = {
    "linear_x": [1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0, 8.0],
    "linear_y": [2.1, 3.9, 6.2, 7.8, 10.3, 11.7, 14.1, 16.0],
    "pearson_r": 0.9991432741,
    "fisher_z_ci95": (0.9950649357, 0.9998515234),
    "n_pairs": 8,
    "cubic_x": [1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0, 8.0],
    "cubic_y": [1.0, 8.0, 27.0, 64.0, 125.0, 216.0, 343.0, 512.0],
    "cubic_spearman_rho": 1.0,
    "cubic_pearson_r": 0.9318317795,
}

ORACLE_O8_REGRESSION: dict[str, Any] = {
    "ols_x": [1.0, 2.0, 3.0, 4.0, 5.0, 6.0],
    "ols_y": [3.0, 5.2, 6.8, 9.1, 11.0, 12.9],
    "intercept": 1.08,
    "slope": 1.9771428571,
    "se_slope": 0.0360272006,
    "r_squared": 0.9986736184,
    "adj_r_squared": 0.9983420229,
    # Symmetric non-separable 40-observation logistic dataset
    "logistic_x": (
        [-2.0] * 8 + [-1.0] * 8 + [0.0] * 8 + [1.0] * 8 + [2.0] * 8
    ),
    "logistic_y": (
        [1, 0, 0, 0, 0, 0, 0, 0]
        + [1, 1, 0, 0, 0, 0, 0, 0]
        + [1, 1, 1, 1, 0, 0, 0, 0]
        + [1, 1, 1, 1, 1, 1, 0, 0]
        + [1, 1, 1, 1, 1, 1, 1, 0]
    ),
}


def _build_o9_hill_points() -> tuple[list[float], list[float]]:
    doses_grid = [0.01, 0.03, 0.1, 0.3, 1.0, 3.0, 10.0, 30.0, 100.0, 300.0, 1000.0]
    doses: list[float] = []
    responses: list[float] = []
    for d in doses_grid:
        exact = 5.0 + (100.0 - 5.0) / (1.0 + (d / 10.0) ** 1.5)
        for offset in (0.3, -0.3):
            doses.append(d)
            responses.append(round(exact + offset, 6))
    return doses, responses


_O9_DOSES, _O9_RESPONSES = _build_o9_hill_points()

ORACLE_O9_PHARMACOLOGY: dict[str, Any] = {
    "doses": _O9_DOSES,
    "responses": _O9_RESPONSES,
    "true_ic50": 10.0,
    "true_log10_ic50": 1.0,
    "true_hill_slope": 1.5,
    "true_bottom": 5.0,
    "true_top": 100.0,
}

ORACLE_O10_SURVIVAL: dict[str, Any] = {
    "group_a": [(2.0, 1), (3.0, 0), (5.0, 1), (6.0, 1), (8.0, 0), (10.0, 1)],
    "group_b": [(6.0, 1), (9.0, 0), (12.0, 1), (14.0, 0), (16.0, 1), (20.0, 0)],
    "group_c": [(1.0, 1), (2.0, 1), (3.0, 1), (4.0, 1), (5.0, 1), (7.0, 0)],
    "group_a_survival": {
        2.0: 5.0 / 6.0,
        5.0: 5.0 / 8.0,
        6.0: 5.0 / 12.0,
        10.0: 0.0,
    },
    "group_a_median": 6.0,
    "group_a_loglog_ci95": {
        2.0: (0.2731228499, 0.9747124267),
        5.0: (0.1418533899, 0.8930506045),
        6.0: (0.0559918649, 0.7665222196),
    },
    "group_a_at_risk": {0.0: 6, 2.0: 6, 5.0: 4, 6.0: 3, 10.0: 1},
    "logrank_ab_chi2": 4.8010695187,
    "logrank_ab_df": 1,
    "logrank_ab_p": 0.0284420753,
    # 20-patient deterministic Cox PH dataset (arm_B=1 reduces hazard; age increases hazard slightly)
    "cox_rows": [
        {"duration": 2.0, "event": 1, "arm_B": 0, "age": 70.0},
        {"duration": 3.0, "event": 1, "arm_B": 0, "age": 68.0},
        {"duration": 4.0, "event": 1, "arm_B": 0, "age": 65.0},
        {"duration": 5.0, "event": 1, "arm_B": 0, "age": 64.0},
        {"duration": 6.0, "event": 0, "arm_B": 0, "age": 60.0},
        {"duration": 7.0, "event": 1, "arm_B": 0, "age": 62.0},
        {"duration": 8.0, "event": 1, "arm_B": 0, "age": 59.0},
        {"duration": 9.0, "event": 1, "arm_B": 0, "age": 58.0},
        {"duration": 11.0, "event": 1, "arm_B": 0, "age": 55.0},
        {"duration": 13.0, "event": 0, "arm_B": 0, "age": 54.0},
        {"duration": 7.0, "event": 1, "arm_B": 1, "age": 69.0},
        {"duration": 10.0, "event": 1, "arm_B": 1, "age": 66.0},
        {"duration": 12.0, "event": 0, "arm_B": 1, "age": 63.0},
        {"duration": 14.0, "event": 1, "arm_B": 1, "age": 61.0},
        {"duration": 16.0, "event": 0, "arm_B": 1, "age": 60.0},
        {"duration": 18.0, "event": 1, "arm_B": 1, "age": 58.0},
        {"duration": 20.0, "event": 0, "arm_B": 1, "age": 56.0},
        {"duration": 22.0, "event": 1, "arm_B": 1, "age": 55.0},
        {"duration": 24.0, "event": 0, "arm_B": 1, "age": 53.0},
        {"duration": 26.0, "event": 0, "arm_B": 1, "age": 51.0},
    ],
}

# Published Shrout & Fleiss (1979) Table 2 exact 6x4 ratings matrix (Psychological Bulletin, 86(2):420-428)
SHROUT_FLEISS_1979_MATRIX: list[list[float]] = [
    [9.0, 2.0, 5.0, 8.0],  # Target 1
    [6.0, 1.0, 3.0, 2.0],  # Target 2
    [8.0, 4.0, 6.0, 8.0],  # Target 3
    [7.0, 1.0, 2.0, 6.0],  # Target 4
    [10.0, 5.0, 6.0, 9.0],  # Target 5
    [6.0, 2.0, 4.0, 7.0],  # Target 6
]

ORACLE_O11_AGREEMENT: dict[str, Any] = {
    "bland_altman": {
        "m1": [10.0, 12.0, 14.0, 16.0, 18.0, 20.0, 22.0, 24.0],
        "m2": [9.0, 11.5, 13.0, 15.5, 16.5, 19.5, 20.5, 23.0],
        "bias": 0.9375,
        "sd_diff": 0.4172614802,
        "loa_lower": 0.1196674988,
        "loa_upper": 1.7553325012,
    },
    "kappa": {
        "matrix": [[10, 2, 0], [1, 12, 2], [0, 1, 12]],
        "unweighted": 0.7737983035,
        "linear": 0.8250728863,
        "quadratic": 0.8796389168,
    },
    "icc_shrout_fleiss_1979": {
        "matrix": SHROUT_FLEISS_1979_MATRIX,
        "bms": 11.2416666667,
        "jms": 32.4861111111,
        "ems": 1.0194444444,
        "wms": 6.2638888889,
        "f_oneway": 1.7946784922,
        "f_twoway": 11.0272479564,
        "models": {
            "ICC(1,1)": 0.1657417684,
            "ICC(2,1)": 0.2897637795,
            "ICC(3,1)": 0.7148407148,
            "ICC(1,k)": 0.4427971337,
            "ICC(2,k)": 0.6200505476,
            "ICC(3,k)": 0.9093155424,
        },
    },
}


def _normal_quantile_approx(p: float) -> float:
    """Acklam's rational approximation to Phi^-1(p) (pure Python stdlib, max abs error < 1.2e-9)."""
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
    plow = 0.02425
    phigh = 1.0 - plow
    if p < plow:
        q = math.sqrt(-2.0 * math.log(p))
        return (((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5]) / (
            (((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q + 1.0
        )
    if p <= phigh:
        q = p - 0.5
        r = q * q
        return (
            (((((a[0] * r + a[1]) * r + a[2]) * r + a[3]) * r + a[4]) * r + a[5]) * q
        ) / (((((b[0] * r + b[1]) * r + b[2]) * r + b[3]) * r + b[4]) * r + 1.0)
    q = math.sqrt(-2.0 * math.log(1.0 - p))
    return -(((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5]) / (
        (((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q + 1.0
    )


def _build_o12_qq_pvalues() -> tuple[list[float], list[float]]:
    n = 1000
    uniform_p = [(i - 0.5) / n for i in range(1, n + 1)]
    scale = math.sqrt(1.5)
    inflated_p: list[float] = []
    for p in uniform_p:
        z = scale * _normal_quantile_approx(p)
        p_inf = math.erfc(abs(z) / math.sqrt(2.0))
        inflated_p.append(max(p_inf, 1e-300))
    return uniform_p, inflated_p


_O12_UNIFORM_P, _O12_INFLATED_P = _build_o12_qq_pvalues()

ORACLE_O12_GENOMICS: dict[str, Any] = {
    "qq_uniform_p": _O12_UNIFORM_P,
    "qq_uniform_lambda_gc": 1.0,
    "qq_inflated_p": _O12_INFLATED_P,
    "qq_inflated_lambda_gc": 1.5,
    "pca_matrix_6x4": [
        [10.0, 2.0, 1.0, 0.5],
        [11.0, 2.5, 1.2, 0.4],
        [12.0, 1.8, 0.9, 0.6],
        [1.0, 10.0, 2.0, 0.5],
        [1.5, 11.2, 2.1, 0.7],
        [0.8, 9.6, 1.9, 0.3],
    ],
    "pca_groups_6": ["Control", "Control", "Control", "Treated", "Treated", "Treated"],
    "sbs96_channels": canonical_sbs96_channels(),
}


# ---------------------------------------------------------------------------
# Deterministic Fixed-Seed Synthetic Dataset Builders (Tiers 3 & 4)
# ---------------------------------------------------------------------------


def build_superplot_data(base_dir: Path, *, seed: int = 42) -> dict[str, Any]:
    """3 groups x 4 biological replicates x 15 technical cells/rep = 180 rows (seed=42)."""
    import numpy as np

    rng = np.random.default_rng(seed)
    groups = [("Control", 10.0), ("DrugA", 14.5), ("DrugB", 18.0)]
    rows: list[dict[str, Any]] = []
    bio_rows: list[dict[str, Any]] = []
    bio_means_by_group: dict[str, list[float]] = {g: [] for g, _ in groups}

    for group_name, shift in groups:
        for rep_idx in range(1, 5):
            rep_id = f"BioRep{rep_idx}"
            rep_mean = float(shift + rng.normal(0.0, 0.9))
            cells = rng.normal(rep_mean, 1.2, size=15)
            observed_bio_mean = float(np.mean(cells))
            bio_means_by_group[group_name].append(observed_bio_mean)
            bio_rows.append(
                {
                    "group": group_name,
                    "replicate": rep_id,
                    "value": round(observed_bio_mean, 6),
                }
            )
            for cell_idx, val in enumerate(cells, start=1):
                rows.append(
                    {
                        "group": group_name,
                        "replicate": rep_id,
                        "cell_id": f"{group_name}_{rep_id}_C{cell_idx}",
                        "value": round(float(val), 6),
                    }
                )

    tsv_path = write_tsv(
        base_dir / "superplot.tsv",
        ["group", "replicate", "cell_id", "value"],
        rows,
    )
    bio_tsv_path = write_tsv(
        base_dir / "superplot_bio_means.tsv",
        ["group", "replicate", "value"],
        bio_rows,
    )
    return {
        "tsv": tsv_path,
        "bio_means_tsv": bio_tsv_path,
        "rows": rows,
        "bio_means_by_group": bio_means_by_group,
        "n_groups": 3,
        "n_bio_per_group": 4,
        "n_tech_per_bio": 15,
        "total_rows": 180,
        "expected_bio_df_denom": 9,
    }


def build_dose_response_data(base_dir: Path, *, seed: int = 101) -> dict[str, Any]:
    """2 compounds x (vehicle 0.0 + 9 log-spaced doses) x 3 replicates (seed=101)."""
    import numpy as np

    rng = np.random.default_rng(seed)
    doses = [0.0, 1e-9, 1e-8, 1e-7, 3e-7, 1e-6, 3e-6, 1e-5, 1e-4, 1e-3]
    compounds = [
        {"name": "CompoundX", "ic50": 1.5e-6, "hill": 1.2, "bottom": 5.0, "top": 100.0},
        {"name": "CompoundY", "ic50": 3.2e-5, "hill": 1.0, "bottom": 10.0, "top": 98.0},
    ]
    rows: list[dict[str, Any]] = []
    per_compound_paths: dict[str, Path] = {}
    for cfg in compounds:
        comp_rows: list[dict[str, Any]] = []
        for dose in doses:
            if dose == 0.0:
                true_resp = cfg["top"]
            else:
                true_resp = cfg["bottom"] + (cfg["top"] - cfg["bottom"]) / (
                    1.0 + (dose / cfg["ic50"]) ** cfg["hill"]
                )
            for rep in range(1, 4):
                obs = float(true_resp + rng.normal(0.0, 1.5))
                row = {
                    "compound": cfg["name"],
                    "dose": dose,
                    "replicate": rep,
                    "response": round(obs, 6),
                }
                rows.append(row)
                comp_rows.append(row)
        per_compound_paths[cfg["name"]] = write_tsv(
            base_dir / f"dose_response_{cfg['name'].lower()}.tsv",
            ["compound", "dose", "replicate", "response"],
            comp_rows,
        )

    tsv_path = write_tsv(
        base_dir / "dose_response.tsv",
        ["compound", "dose", "replicate", "response"],
        rows,
    )
    return {
        "tsv": tsv_path,
        "per_compound_tsv": per_compound_paths,
        "compounds": compounds,
        "vehicle_dose": 0.0,
    }


def build_oncology_rct_cohort(base_dir: Path, *, seed: int = 202) -> dict[str, Any]:
    """Phase III RCT cohort: survival, waterfall, swimmer, spider, proportions (seed=202)."""
    import numpy as np

    rng = np.random.default_rng(seed)

    # (a) Survival cohort (N=120: 60 Control, 60 Treatment)
    surv_rows: list[dict[str, Any]] = []
    for idx in range(120):
        is_tx = idx >= 60
        arm = "Treatment" if is_tx else "Control"
        arm_num = 1 if is_tx else 0
        age = round(float(rng.normal(62.0, 8.5)), 1)
        stage = int(rng.choice([2, 3, 4], p=[0.2, 0.45, 0.35]))
        biomarker_pos = int(rng.choice([0, 1], p=[0.5, 0.5]))
        base_rate = 0.044 if is_tx else 0.080
        rate = base_rate * math.exp(0.015 * (age - 62.0) + 0.25 * (stage - 3))
        event_time = float(rng.exponential(1.0 / rate))
        censor_time = float(rng.uniform(8.0, 36.0))
        if event_time <= censor_time:
            duration = round(max(0.5, event_time), 3)
            event = 1
        else:
            duration = round(max(0.5, censor_time), 3)
            event = 0
        surv_rows.append(
            {
                "patient_id": f"PT{idx + 1:03d}",
                "arm": arm,
                "arm_tx": arm_num,
                "duration": duration,
                "event": event,
                "age": age,
                "stage": stage,
                "biomarker_pos": biomarker_pos,
            }
        )
    survival_tsv = write_tsv(
        base_dir / "survival.tsv",
        ["patient_id", "arm", "arm_tx", "duration", "event", "age", "stage", "biomarker_pos"],
        surv_rows,
    )

    # (b) Waterfall (N=36)
    wf_changes = np.concatenate(
        [
            rng.uniform(-85.0, -32.0, size=14),
            rng.uniform(-28.0, 18.0, size=13),
            rng.uniform(22.0, 65.0, size=9),
        ]
    )
    rng.shuffle(wf_changes)
    wf_rows: list[dict[str, Any]] = []
    for i, chg in enumerate(wf_changes, start=1):
        val = round(float(chg), 2)
        if val <= -30.0:
            resp = "PR"
        elif val >= 20.0:
            resp = "PD"
        else:
            resp = "SD"
        wf_rows.append(
            {
                "patient": f"PT{i:02d}",
                "change": val,
                "response": resp,
                "group": "Treatment" if i <= 20 else "Control",
            }
        )
    waterfall_tsv = write_tsv(
        base_dir / "waterfall.tsv",
        ["patient", "change", "response", "group"],
        wf_rows,
    )

    # (c) Swimmer (N=24)
    swim_rows: list[dict[str, Any]] = []
    for i in range(1, 25):
        dur = round(float(rng.uniform(2.5, 24.0)), 2)
        ongoing = int(dur > 13.0 and (i % 2 == 0))
        event_type = "CR" if dur > 18.0 else ("PR" if dur > 9.0 else "PD")
        event_time = round(dur * 0.45, 2)
        swim_rows.append(
            {
                "patient": f"SW{i:02d}",
                "duration": dur,
                "group": "Treatment" if i <= 12 else "Control",
                "ongoing": ongoing,
                "event_time": event_time,
                "event_label": event_type,
            }
        )
    swimmer_tsv = write_tsv(
        base_dir / "swimmer.tsv",
        ["patient", "duration", "group", "ongoing", "event_time", "event_label"],
        swim_rows,
    )

    # (d) Spider trajectories (N=18, weeks 0,4,8,12,16,24; 3 patients miss week 12)
    weeks = [0, 4, 8, 12, 16, 24]
    spider_rows: list[dict[str, Any]] = []
    for i in range(1, 19):
        slope = float(rng.uniform(-3.0, 2.0))
        grp = "Treatment" if i <= 10 else "Control"
        for wk in weeks:
            if i in (3, 7, 14) and wk == 12:
                continue  # deliberate missing visit
            val = 0.0 if wk == 0 else round(float(slope * wk + rng.normal(0.0, 4.0)), 2)
            spider_rows.append(
                {"patient": f"SP{i:02d}", "time": wk, "change": val, "group": grp}
            )
    spider_tsv = write_tsv(
        base_dir / "spider.tsv",
        ["patient", "time", "change", "group"],
        spider_rows,
    )

    # (e) Proportions summary & raw binary response table (ArmA 34/60, ArmB 18/60 + 4 NA rows)
    prop_rows = [
        {"group": "Treatment", "events": 34, "total": 60},
        {"group": "Control", "events": 18, "total": 60},
    ]
    proportions_tsv = write_tsv(
        base_dir / "proportions.tsv",
        ["group", "events", "total"],
        prop_rows,
    )
    binary_rows: list[dict[str, Any]] = []
    for i in range(60):
        binary_rows.append({"arm": "Treatment", "responder": 1 if i < 34 else 0})
    for i in range(60):
        binary_rows.append({"arm": "Control", "responder": 1 if i < 18 else 0})
    for i in range(4):
        binary_rows.append({"arm": "Treatment" if i < 2 else "Control", "responder": None})
    response_binary_tsv = write_tsv(
        base_dir / "response_binary.tsv",
        ["arm", "responder"],
        binary_rows,
    )

    return {
        "survival_tsv": survival_tsv,
        "waterfall_tsv": waterfall_tsv,
        "swimmer_tsv": swimmer_tsv,
        "spider_tsv": spider_tsv,
        "proportions_tsv": proportions_tsv,
        "response_binary_tsv": response_binary_tsv,
        "wilson_oracle": {
            "Treatment": {"events": 34, "total": 60, "p": 34.0 / 60.0, "ci95": (0.441034, 0.684276)},
            "Control": {"events": 18, "total": 60, "p": 18.0 / 60.0, "ci95": (0.198982, 0.425087)},
        },
    }


def build_agreement_concordance_data(base_dir: Path, *, seed: int = 303) -> dict[str, Any]:
    """Bland-Altman, 3x3 Kappa, exact Shrout & Fleiss (1979) Table 2 ICC, & Wilson proportions."""
    import numpy as np

    rng = np.random.default_rng(seed)

    # (a) Bland-Altman (N=48, true bias +1.5, diff SD ~2.0)
    ref = rng.uniform(20.0, 100.0, size=48)
    diffs = rng.normal(1.5, 2.0, size=48)
    ba_rows = [
        {
            "subject": f"S{i + 1:02d}",
            "method1": round(float(ref[i] + diffs[i]), 5),
            "method2": round(float(ref[i]), 5),
        }
        for i in range(48)
    ]
    ba_tsv = write_tsv(base_dir / "bland_altman.tsv", ["subject", "method1", "method2"], ba_rows)

    # (b) Exact 3x3 ordinal rater confusion matrix [[18,2,0],[3,15,2],[0,3,17]] (N=60)
    conf = [[18, 2, 0], [3, 15, 2], [0, 3, 17]]
    kappa_rows: list[dict[str, Any]] = []
    sample_idx = 0
    for r1 in range(3):
        for r2 in range(3):
            for _ in range(conf[r1][r2]):
                sample_idx += 1
                kappa_rows.append({"case_id": f"C{sample_idx:02d}", "rater1": r1, "rater2": r2})
    kappa_tsv = write_tsv(base_dir / "kappa.tsv", ["case_id", "rater1", "rater2"], kappa_rows)

    # (c) Exact Shrout & Fleiss (1979) Table 2 6x4 matrix (both wide and long formats)
    icc_wide_rows = [
        {
            "target": f"T{i + 1}",
            "R1": row[0],
            "R2": row[1],
            "R3": row[2],
            "R4": row[3],
        }
        for i, row in enumerate(SHROUT_FLEISS_1979_MATRIX)
    ]
    icc_wide_tsv = write_tsv(
        base_dir / "icc_shrout_fleiss_wide.tsv",
        ["target", "R1", "R2", "R3", "R4"],
        icc_wide_rows,
    )
    icc_long_rows = [
        {"target": f"T{i + 1}", "rater": f"R{j + 1}", "score": val}
        for i, row in enumerate(SHROUT_FLEISS_1979_MATRIX)
        for j, val in enumerate(row)
    ]
    icc_long_tsv = write_tsv(
        base_dir / "icc_shrout_fleiss_long.tsv",
        ["target", "rater", "score"],
        icc_long_rows,
    )

    # (d) Diagnostic sensitivity proportions (MethodA: 42/50, MethodB: 28/50)
    diag_prop_tsv = write_tsv(
        base_dir / "diagnostic_proportions.tsv",
        ["group", "events", "total"],
        [
            {"group": "MethodA", "events": 42, "total": 50},
            {"group": "MethodB", "events": 28, "total": 50},
        ],
    )

    return {
        "bland_altman_tsv": ba_tsv,
        "kappa_tsv": kappa_tsv,
        "icc_wide_tsv": icc_wide_tsv,
        "icc_long_tsv": icc_long_tsv,
        "proportions_tsv": diag_prop_tsv,
        "kappa_oracle": {"unweighted": 0.750000, "linear": 0.812500, "quadratic": 0.875000},
        "icc_oracle": ORACLE_O11_AGREEMENT["icc_shrout_fleiss_1979"],
        "wilson_oracle": {
            "MethodA": {"events": 42, "total": 50, "p": 0.84, "ci95": (0.714858, 0.916626)},
            "MethodB": {"events": 28, "total": 50, "p": 0.56, "ci95": (0.423060, 0.688378)},
        },
    }


def build_genomics_de_tables(base_dir: Path, *, seed: int = 404) -> dict[str, Any]:
    """400-gene DE tables in DESeq2, edgeR, and limma schemas with exact NA & padj==0 counts."""
    import numpy as np

    rng = np.random.default_rng(seed)
    deseq_rows: list[dict[str, Any]] = []
    edger_rows: list[dict[str, Any]] = []
    limma_rows: list[dict[str, Any]] = []

    def _append_gene(gene: str, lfc: float, padj: float | None, expr: float) -> None:
        deseq_rows.append(
            {"gene": gene, "log2FoldChange": round(lfc, 5), "padj": padj, "baseMean": round(expr, 3)}
        )
        edger_rows.append(
            {"gene": gene, "logFC": round(lfc, 5), "FDR": padj, "logCPM": round(math.log2(max(expr, 1.0)), 4)}
        )
        limma_rows.append(
            {"gene": gene, "logFC": round(lfc, 5), "adj.P.Val": padj, "AveExpr": round(math.log2(max(expr, 1.0)), 4)}
        )

    # 3 underflow padj==0.0 up-regulated genes (counted in the 22 up-regulated)
    for i in range(1, 4):
        _append_gene(f"GENE_ZERO_{i}", float(2.5 + 0.5 * i), 0.0, float(rng.uniform(200.0, 2000.0)))

    # 19 more up-regulated (log2FC >= 1.0, padj < 0.05) -> total 22 up
    for i in range(1, 20):
        _append_gene(
            f"GENE_UP_{i:02d}",
            float(rng.uniform(1.2, 4.5)),
            float(10.0 ** rng.uniform(-12.0, -1.5)),
            float(rng.uniform(50.0, 1500.0)),
        )

    # 18 down-regulated (log2FC <= -1.0, padj < 0.05)
    for i in range(1, 19):
        _append_gene(
            f"GENE_DN_{i:02d}",
            float(-rng.uniform(1.2, 4.5)),
            float(10.0 ** rng.uniform(-12.0, -1.5)),
            float(rng.uniform(50.0, 1500.0)),
        )

    # 15 NA rows (padj=NA)
    for i in range(1, 16):
        _append_gene(f"GENE_NA_{i:02d}", float(rng.normal(0.0, 0.5)), None, float(rng.uniform(1.0, 20.0)))

    # 345 background non-significant genes (|log2FC| < 0.8 or padj >= 0.10)
    for i in range(1, 346):
        _append_gene(
            f"GENE_BG_{i:03d}",
            float(rng.uniform(-0.75, 0.75)),
            float(rng.uniform(0.10, 0.99)),
            float(rng.uniform(10.0, 800.0)),
        )

    deseq_tsv = write_tsv(
        base_dir / "deseq2.tsv", ["gene", "log2FoldChange", "padj", "baseMean"], deseq_rows
    )
    edger_tsv = write_tsv(base_dir / "edger.tsv", ["gene", "logFC", "FDR", "logCPM"], edger_rows)
    limma_tsv = write_tsv(
        base_dir / "limma.tsv", ["gene", "logFC", "adj.P.Val", "AveExpr"], limma_rows
    )

    return {
        "deseq2_tsv": deseq_tsv,
        "edger_tsv": edger_tsv,
        "limma_tsv": limma_tsv,
        "total_n": 400,
        "evaluable_n": 385,
        "na_excluded_n": 15,
        "zero_padj_capped_n": 3,
        "up_n": 22,
        "down_n": 18,
    }


def build_gwas_10k_data(base_dir: Path, *, seed: int = 505) -> dict[str, Any]:
    """10,032-SNP GWAS table across chr1..chr22: 10,000 null + 20 chr6 hits + 2 p==0 + 10 NA."""
    import numpy as np

    rng = np.random.default_rng(seed)
    rows: list[dict[str, Any]] = []
    snp_id = 0

    # 10,000 uniform null SNPs across chr1..chr22
    for i in range(10000):
        snp_id += 1
        chrom_num = (i % 22) + 1
        pos = (i // 22 + 1) * 50000
        pval = float(rng.uniform(1e-4, 1.0))
        rows.append({"snp": f"rs{snp_id}", "chr": f"chr{chrom_num}", "pos": pos, "p": pval})

    # 20 significant chr6 hits
    for j in range(20):
        snp_id += 1
        pval = float(10.0 ** rng.uniform(-12.0, -8.2))
        rows.append({"snp": f"rs_hit_{j + 1}", "chr": "chr6", "pos": 30_000_000 + j * 10000, "p": pval})

    # 2 exact p == 0.0 SNPs
    for j in range(2):
        snp_id += 1
        rows.append({"snp": f"rs_zero_{j + 1}", "chr": "chr6", "pos": 31_000_000 + j * 10000, "p": 0.0})

    # 10 NA SNPs
    for j in range(10):
        snp_id += 1
        rows.append({"snp": f"rs_na_{j + 1}", "chr": "chr1", "pos": 90_000_000 + j * 10000, "p": None})

    tsv_path = write_tsv(base_dir / "gwas_10k.tsv", ["snp", "chr", "pos", "p"], rows)
    return {
        "tsv": tsv_path,
        "total_n": len(rows),
        "evaluable_n": len(rows) - 10,
        "na_excluded_n": 10,
        "zero_p_capped_n": 2,
    }


def build_pca_matrix_data(base_dir: Path, *, seed: int = 606) -> dict[str, Any]:
    """30 samples x 20 features in 3 clusters + precomputed SVD scores/variance ratios (seed=606)."""
    import numpy as np

    rng = np.random.default_rng(seed)
    centers = {
        "GroupA": np.concatenate([np.full(7, 4.0), np.full(13, 0.0)]),
        "GroupB": np.concatenate([np.full(7, -4.0), np.full(7, 4.0), np.full(6, 0.0)]),
        "GroupC": np.concatenate([np.full(14, -1.0), np.full(6, 5.0)]),
    }
    matrix_rows: list[list[float]] = []
    sample_ids: list[str] = []
    groups: list[str] = []
    for grp, center in centers.items():
        for i in range(10):
            sample_ids.append(f"{grp}_S{i + 1:02d}")
            groups.append(grp)
            matrix_rows.append((center + rng.normal(0.0, 1.0, size=20)).tolist())

    X = np.asarray(matrix_rows, dtype=float)
    Xc = X - X.mean(axis=0, keepdims=True)
    u, s, _vt = np.linalg.svd(Xc, full_matrices=False)
    evr = (s ** 2) / float(np.sum(s ** 2))
    scores = u * s

    feature_cols = [f"F{j + 1:02d}" for j in range(20)]
    raw_rows = [
        {"sample": sample_ids[i], "group": groups[i], **{feature_cols[j]: round(float(X[i, j]), 6) for j in range(20)}}
        for i in range(len(sample_ids))
    ]
    raw_tsv = write_tsv(base_dir / "pca_raw.tsv", ["sample", "group", *feature_cols], raw_rows)

    precomp_rows = [
        {
            "sample": sample_ids[i],
            "group": groups[i],
            "PC1": round(float(scores[i, 0]), 6),
            "PC2": round(float(scores[i, 1]), 6),
            "PC3": round(float(scores[i, 2]), 6),
        }
        for i in range(len(sample_ids))
    ]
    precomp_tsv = write_tsv(
        base_dir / "pca_scores.tsv",
        ["sample", "group", "PC1", "PC2", "PC3"],
        precomp_rows,
    )
    return {
        "raw_tsv": raw_tsv,
        "scores_tsv": precomp_tsv,
        "matrix": X,
        "groups": groups,
        "sample_ids": sample_ids,
        "explained_variance_ratio": evr.tolist(),
    }


def build_sbs96_spectrum_data(base_dir: Path, *, seed: int = 707) -> dict[str, Any]:
    """Canonical 96-channel SBS spectrum (total=1000) + 95-channel missing-channel variant."""
    channels = canonical_sbs96_channels()
    counts: list[int] = []
    for ch in channels:
        # Enrich N[C>T]G (SBS1-like CpG deamination)
        if "[C>T]G" in ch:
            counts.append(100)
        else:
            counts.append(6)
    # Adjust first channel so total is exactly 1000
    diff = 1000 - sum(counts)
    counts[0] += diff
    assert sum(counts) == 1000

    rows = [{"channel": ch, "count": cnt} for ch, cnt in zip(channels, counts)]
    full_tsv = write_tsv(base_dir / "sbs96_full.tsv", ["channel", "count"], rows)
    partial_tsv = write_tsv(base_dir / "sbs96_missing_one.tsv", ["channel", "count"], rows[:-1])
    return {
        "full_tsv": full_tsv,
        "partial_tsv": partial_tsv,
        "channels": channels,
        "counts": counts,
        "total_count": 1000,
        "missing_channel": channels[-1],
    }


def build_enrichment_table(base_dir: Path, *, seed: int = 708) -> dict[str, Any]:
    """18 pathway enrichment rows including 1 padj==0.0 row and distinct gene counts 5..65."""
    pathways = [
        ("Cell cycle checkpoint", 0.34, 65, 0.0, "Reactome"),
        ("DNA replication", 0.31, 58, 1.2e-14, "Reactome"),
        ("TP53 transcriptional regulation", 0.28, 52, 4.5e-11, "Reactome"),
        ("Homologous recombination", 0.26, 46, 2.1e-9, "KEGG"),
        ("Mismatch repair", 0.24, 41, 8.3e-8, "KEGG"),
        ("Interferon gamma response", 0.23, 38, 3.4e-7, "Hallmark"),
        ("E2F targets", 0.22, 35, 1.1e-6, "Hallmark"),
        ("G2M checkpoint", 0.20, 32, 4.8e-6, "Hallmark"),
        ("MYC targets V1", 0.19, 29, 1.9e-5, "Hallmark"),
        ("Oxidative phosphorylation", 0.17, 25, 6.2e-5, "Hallmark"),
        ("Apoptosis signaling", 0.16, 22, 2.3e-4, "KEGG"),
        ("PI3K-AKT signaling", 0.15, 20, 8.7e-4, "KEGG"),
        ("MAPK cascade", 0.14, 18, 2.1e-3, "GO:BP"),
        ("Angiogenesis", 0.12, 15, 5.4e-3, "GO:BP"),
        ("Extracellular matrix organization", 0.11, 13, 1.2e-2, "GO:BP"),
        ("Cytokine-receptor interaction", 0.10, 10, 2.1e-2, "KEGG"),
        ("Glycolysis", 0.09, 8, 3.4e-2, "Hallmark"),
        ("Fatty acid metabolism", 0.08, 5, 4.5e-2, "Hallmark"),
    ]
    rows = [
        {"term": t, "ratio": r, "count": c, "padj": p, "category": cat}
        for t, r, c, p, cat in pathways
    ]
    tsv_path = write_tsv(
        base_dir / "enrichment.tsv",
        ["term", "ratio", "count", "padj", "category"],
        rows,
    )
    return {
        "tsv": tsv_path,
        "rows": rows,
        "zero_padj_capped_n": 1,
    }


def build_vaf_coverage_data(base_dir: Path, *, seed: int = 808) -> dict[str, Any]:
    """200 somatic variants with bimodal VAF in [0, 1] and sequencing depth in [0, 250]."""
    import numpy as np

    rng = np.random.default_rng(seed)
    vaf_clonal = np.clip(rng.normal(0.48, 0.06, size=110), 0.01, 0.99)
    vaf_sub = np.clip(rng.normal(0.18, 0.05, size=90), 0.01, 0.99)
    vafs = np.concatenate([vaf_clonal, vaf_sub])
    depths = np.concatenate([np.zeros(5), rng.integers(30, 251, size=195).astype(float)])

    vaf_rows = [
        {"group": "Clonal" if i < 110 else "Subclonal", "value": round(float(vafs[i]), 4)}
        for i in range(200)
    ]
    depth_rows = [
        {"group": "Tumor" if i < 100 else "Normal", "value": round(float(depths[i]), 1)}
        for i in range(200)
    ]
    vaf_tsv = write_tsv(base_dir / "vaf.tsv", ["group", "value"], vaf_rows)
    depth_tsv = write_tsv(base_dir / "coverage.tsv", ["group", "value"], depth_rows)
    return {
        "vaf_tsv": vaf_tsv,
        "coverage_tsv": depth_tsv,
        "n_variants": 200,
    }


def build_external_r_lmm_stats(base_dir: Path) -> dict[str, Any]:
    """Canonical external R lme4/glmmTMB stats.json fixture conforming to PROJECT.md Interface Contract #1."""
    payload: dict[str, Any] = {
        "schema_version": 1,
        "analysis_id": "r_lmm_biomarker_longitudinal_001",
        "method": "linear_mixed_model",
        "engine": {"name": "R", "version": "4.4.1"},
        "design": {
            "experimental_unit": "patient",
            "paired": True,
            "replicate_structure": "clustered",
            "groups": ["Placebo", "LowDose", "HighDose"],
            "control_group": "Placebo",
            "domain_context": "clinical",
        },
        "sample_sizes": {
            "total_n": 90,
            "evaluable_n": 87,
            "missing_n": 3,
            "excluded_n": 3,
            "n_per_group": {"Placebo": 29, "LowDose": 29, "HighDose": 29},
        },
        "parameters": {
            "formula": "biomarker ~ treatment + time + (1 | patient_id)",
            "reml": True,
            "correction": "holm",
            "ci_level": 0.95,
            "alpha": 0.05,
        },
        "comparisons": [
            {
                "group1": "LowDose",
                "group2": "Placebo",
                "method": "lmm_emmeans_contrast",
                "statistic": 2.41,
                "p_raw": 0.0182,
                "p_adjusted": 0.0364,
                "adjustment_method": "holm",
                "significant": True,
                "alpha": 0.05,
                "effect_size": 1.85,
                "effect_size_name": "mean_difference",
                "ci_lower": 0.34,
                "ci_upper": 3.36,
                "ci_level": 0.95,
                "alternative": "two-sided",
                "n1": 29,
                "n2": 29,
            },
            {
                "group1": "HighDose",
                "group2": "Placebo",
                "method": "lmm_emmeans_contrast",
                "statistic": 4.82,
                "p_raw": 0.000012,
                "p_adjusted": 0.000036,
                "adjustment_method": "holm",
                "significant": True,
                "alpha": 0.05,
                "effect_size": 3.92,
                "effect_size_name": "mean_difference",
                "ci_lower": 2.31,
                "ci_upper": 5.53,
                "ci_level": 0.95,
                "alternative": "two-sided",
                "n1": 29,
                "n2": 29,
            },
            {
                "group1": "HighDose",
                "group2": "LowDose",
                "method": "lmm_emmeans_contrast",
                "statistic": 2.10,
                "p_raw": 0.0391,
                "p_adjusted": 0.0391,
                "adjustment_method": "holm",
                "significant": True,
                "alpha": 0.05,
                "effect_size": 2.07,
                "effect_size_name": "mean_difference",
                "ci_lower": 0.11,
                "ci_upper": 4.03,
                "ci_level": 0.95,
                "alternative": "two-sided",
                "n1": 29,
                "n2": 29,
            },
        ],
        "model": {
            "model_type": "lmm",
            "formula": "biomarker ~ treatment + time + (1 | patient_id)",
            "converged": True,
            "coefficients": [
                {
                    "term": "LowDose vs Placebo",
                    "estimate": 1.85,
                    "std_error": 0.77,
                    "statistic": 2.41,
                    "p_raw": 0.0182,
                    "p_adjusted": 0.0364,
                    "ci_lower": 0.34,
                    "ci_upper": 3.36,
                },
                {
                    "term": "HighDose vs Placebo",
                    "estimate": 3.92,
                    "std_error": 0.81,
                    "statistic": 4.82,
                    "p_raw": 0.000012,
                    "p_adjusted": 0.000036,
                    "ci_lower": 2.31,
                    "ci_upper": 5.53,
                },
                {
                    "term": "Time (per week)",
                    "estimate": 0.45,
                    "std_error": 0.12,
                    "statistic": 3.75,
                    "p_raw": 0.00031,
                    "p_adjusted": 0.00062,
                    "ci_lower": 0.21,
                    "ci_upper": 0.69,
                },
            ],
        },
        "provenance": {
            "source_file": "longitudinal_biomarker.tsv",
            "generated_by": "R lme4::lmer 1.1-35.5",
            "timestamp_utc": "2026-12-03T10:00:00Z",
            "external_script": "scripts/fit_lmm.R",
            "notes": "Random intercept per patient; Holm adjustment applied to pairwise contrasts.",
        },
        "warnings": [],
    }
    stats_path = write_json(base_dir / "stats_r_lmm.json", payload)
    return {"path": stats_path, "payload": payload}
