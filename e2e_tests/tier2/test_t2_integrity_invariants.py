"""Tier 2 E2E Statistical Integrity Invariants (SII-01..SII-07) & Clean-Room Audits (CR-01..CR-03).

Enforces every Statistical Integrity & Clean-Room rule in `ORIGINAL_REQUEST.md`, `PROJECT.md`,
and `AGENTS.md` with falsifiable end-to-end assertions across stats, plots, contracts, manifests,
and QC auditors.
"""

from __future__ import annotations

import ast
import json
import math
import re
from pathlib import Path
from typing import Any

import pytest
import tomllib

from e2e_tests.fixtures_data import (
    ORACLE_O4_OMNIBUS_POSTHOC,
    ORACLE_O10_SURVIVAL,
    ORACLE_O12_GENOMICS,
    write_tsv,
)
from e2e_tests.helpers import (
    assert_clean_room_source,
    assert_dense_scatter_rasterized_vector_axes,
    assert_no_bracket_overlap,
    assert_valid_pdf,
    assert_y_headroom_contains_brackets,
    call_with_supported_kwargs,
    extract_axes_texts,
    extract_pdf_text,
    find_comparison,
    first_not_none,
    resolve_cli_flag,
    resolve_stats_method,
    run_scifig_cli,
    sha256_file,
    validate_stats_json_payload,
)

pytestmark = [pytest.mark.e2e, pytest.mark.tier2]


def _extract_vertical_errorbar_segments(ax: Any) -> list[dict[str, float]]:
    """Extract all finite vertical data-space line segments (LineCollection + 2-pt Line2D) on `ax`."""
    segments: list[dict[str, float]] = []

    for coll in ax.collections:
        if hasattr(coll, "get_segments"):
            for seg in coll.get_segments():
                if len(seg) != 2:
                    continue
                try:
                    x0, y0 = float(seg[0][0]), float(seg[0][1])
                    x1, y1 = float(seg[1][0]), float(seg[1][1])
                except (TypeError, ValueError, IndexError):
                    continue
                if not all(math.isfinite(v) for v in (x0, y0, x1, y1)):
                    continue
                if abs(x0 - x1) < 1e-4 and abs(y1 - y0) > 1e-9:
                    y_low, y_high = min(y0, y1), max(y0, y1)
                    segments.append({
                        "x": 0.5 * (x0 + x1),
                        "y_low": y_low,
                        "y_high": y_high,
                        "span": y_high - y_low,
                        "center": 0.5 * (y_low + y_high),
                    })

    for ln in ax.lines:
        if ln.get_transform() != ax.transData:
            continue
        xs = ln.get_xdata()
        ys = ln.get_ydata()
        if len(xs) != 2 or len(ys) != 2:
            continue
        try:
            x0, x1 = float(xs[0]), float(xs[1])
            y0, y1 = float(ys[0]), float(ys[1])
        except (TypeError, ValueError):
            continue
        if not all(math.isfinite(v) for v in (x0, y0, x1, y1)):
            continue
        if abs(x0 - x1) < 1e-4 and abs(y1 - y0) > 1e-9:
            y_low, y_high = min(y0, y1), max(y0, y1)
            segments.append({
                "x": 0.5 * (x0 + x1),
                "y_low": y_low,
                "y_high": y_high,
                "span": y_high - y_low,
                "center": 0.5 * (y_low + y_high),
            })

    return segments


def _resolve_group_x(ax: Any, group_label: str, fallback_index: int = 0) -> float:
    ax.figure.canvas.draw()
    xticks = [float(t) for t in ax.get_xticks()]
    xlabels = [t.get_text().strip() for t in ax.get_xticklabels()]
    target = group_label.lower()
    for xt, lbl in zip(xticks, xlabels):
        if target in lbl.lower():
            return xt
    if len(xticks) > fallback_index:
        return xticks[fallback_index]
    return float(fallback_index)


# ---------------------------------------------------------------------------
# SII-01: Experimental unit & biological vs technical replicate honesty
# ---------------------------------------------------------------------------


def test_sii01_experimental_unit_and_replicate_honesty(tmp_path: Path) -> None:
    """SII-01: Nested replicate contract without experimental_unit fails --strict; SuperPlot uses n_bio."""
    import matplotlib.pyplot as plt
    import numpy as np

    from scifig.contract import new_contract, save_contract
    from scifig.plots import make_superplot
    from scifig.qc import audit_statistics_contract

    # (a) Contract with biological_and_technical structure missing experimental_unit
    contract = new_contract(
        "fig_sii01_nested",
        purpose="manuscript",
        claim="Nested biological/technical assay requires explicit experimental unit.",
    )
    contract["statistics"] = {
        "replicate_structure": "biological_and_technical",
        "error_bar_type": "SD",
        "tests_declared": ["anova"],
        "annotation_style": "explicit_p",
        "domain_context": "experimental",
        "normality_gate_used": False,
    }
    rep = audit_statistics_contract(contract, project_root=tmp_path)
    findings = rep["findings"]
    assert any(f["severity"] in ("warning", "error") for f in findings), (
        f"Expected warning/error for missing experimental_unit under biological_and_technical: {rep!r}"
    )

    c_path = save_contract(contract, tmp_path / "sii01_missing_unit.yaml")
    cli_strict = run_scifig_cli(["audit", "--contract", str(c_path), "--strict"], cwd=tmp_path)
    assert cli_strict.returncode == 2

    # Adding explicit experimental_unit clears the finding
    contract["statistics"]["experimental_unit"] = "biological_replicate"
    rep_clean = audit_statistics_contract(contract, project_root=tmp_path)
    assert not [f for f in rep_clean["findings"] if f["severity"] in ("warning", "error")], (
        f"Expected clean audit after adding experimental_unit, got: {rep_clean!r}"
    )
    c_ok_path = save_contract(contract, tmp_path / "sii01_with_unit.yaml")
    run_scifig_cli(["audit", "--contract", str(c_ok_path), "--strict"], cwd=tmp_path).assert_ok()

    # (b) SuperPlot grand summary strictly reflects biological-replicate n_bio=3 (never technical n_tech=60)
    tech_offs = np.linspace(-0.8, 0.8, 20)
    rows = []
    for grp, bio_means in (("Ctrl", [10.0, 12.0, 14.0]), ("Tx", [16.0, 18.0, 20.0])):
        for idx, m in enumerate(bio_means, start=1):
            for off in tech_offs:
                rows.append({"group": grp, "replicate": f"B{idx}", "value": round(float(m + off), 6)})

    fig, ax = plt.subplots()
    try:
        call_with_supported_kwargs(
            make_superplot,
            ax,
            rows,
            required_alias_kwargs={("error", "error_bar", "uncertainty", "error_type"): "sd"},
            seed=42,
        )
        ctrl_x = _resolve_group_x(ax, "Ctrl", fallback_index=0)
        segs = [s for s in _extract_vertical_errorbar_segments(ax) if abs(s["x"] - ctrl_x) < 0.35]
        assert segs, f"Missing Ctrl grand summary errorbar at x={ctrl_x}"
        seg = max(segs, key=lambda s: s["span"])
        assert seg["center"] == pytest.approx(12.0, abs=0.05)
        assert seg["span"] == pytest.approx(4.0, abs=0.1), (
            f"SuperPlot SD span {seg['span']:.4f} != biological 2*SD=4.0"
        )
    finally:
        plt.close(fig)


# ---------------------------------------------------------------------------
# SII-02: Explicit uncertainty labeling (SD / SEM / IQR / CI95)
# ---------------------------------------------------------------------------


def test_sii02_explicit_uncertainty_labeling(tmp_path: Path) -> None:
    """SII-02: make_summary_errorbar rejects omitted/unknown error metric; missing error_bar_type fails --strict."""
    import matplotlib.pyplot as plt

    from scifig.contract import new_contract, save_contract
    from scifig.plots import make_summary_errorbar
    from scifig.qc import audit_statistics_contract

    # (a) Primitive rejects unknown or empty/None error metric
    data = {"Ctrl": [10.0, 12.0, 14.0, 16.0, 18.0], "Tx": [15.0, 17.0, 19.0, 21.0, 23.0]}
    for bad_metric in ("unknown_bar", "", None):
        fig, ax = plt.subplots()
        try:
            with pytest.raises(ValueError):
                call_with_supported_kwargs(
                    make_summary_errorbar,
                    ax,
                    data,
                    required_alias_kwargs={("error", "error_bar", "uncertainty", "error_type"): bad_metric},
                )
        finally:
            plt.close(fig)

    # (b) Contract declaring stats without error_bar_type triggers warning & fails --strict
    contract = new_contract(
        "fig_sii02_errbar",
        purpose="manuscript",
        claim="Quantitative comparison requiring explicit uncertainty definition.",
    )
    contract["statistics"] = {
        "experimental_unit": "mouse",
        "replicate_structure": "independent",
        "tests_declared": ["welch_t"],
        "annotation_style": "explicit_p",
        "domain_context": "experimental",
        "normality_gate_used": False,
    }
    rep_miss = audit_statistics_contract(contract, project_root=tmp_path)
    assert any(f["severity"] in ("warning", "error") for f in rep_miss["findings"]), (
        f"Expected warning/error when error_bar_type is omitted: {rep_miss!r}"
    )
    c_miss = save_contract(contract, tmp_path / "sii02_miss.yaml")
    assert run_scifig_cli(["audit", "--contract", str(c_miss), "--strict"], cwd=tmp_path).returncode == 2

    # (c) Providing valid error_bar_type: "CI95" clears that finding
    contract["statistics"]["error_bar_type"] = "CI95"
    rep_ok = audit_statistics_contract(contract, project_root=tmp_path)
    assert not [f for f in rep_ok["findings"] if f["severity"] in ("warning", "error")], (
        f"Valid error_bar_type='CI95' should clear findings, got: {rep_ok!r}"
    )
    c_ok = save_contract(contract, tmp_path / "sii02_ok.yaml")
    run_scifig_cli(["audit", "--contract", str(c_ok), "--strict"], cwd=tmp_path).assert_ok()


# ---------------------------------------------------------------------------
# SII-03: No normality-gate automatic test switching
# ---------------------------------------------------------------------------


def test_sii03_no_normality_gate_auto_selection(repo_root: Path, tmp_path: Path) -> None:
    """SII-03: Skewed data passed to --method welch MUST execute Welch (exact t); normality_gate_used fails --strict."""
    from scifig.contract import new_contract, save_contract
    from scifig.qc import audit_statistics_contract

    # (a) Extremely right-skewed positive data (Shapiro-Wilk p < 1e-4)
    ctrl = [1.0, 1.1, 1.2, 1.3, 1.4, 1.5, 1.6, 1.7, 50.0, 200.0]
    tx = [2.0, 2.2, 2.5, 2.8, 3.0, 3.2, 3.5, 4.0, 150.0, 600.0]

    # Exact closed-form Welch t-statistic (independent pure-Python computation)
    def _mean_var(xs: list[float]) -> tuple[float, float]:
        m = sum(xs) / len(xs)
        v = sum((x - m) ** 2 for x in xs) / (len(xs) - 1)
        return m, v

    m1, v1 = _mean_var(ctrl)
    m2, v2 = _mean_var(tx)
    expected_welch_t_abs = abs((m2 - m1) / math.sqrt(v1 / len(ctrl) + v2 / len(tx)))

    skew_tsv = write_tsv(
        tmp_path / "sii03_skewed.tsv",
        ["group", "value"],
        [("Ctrl", v) for v in ctrl] + [("Tx", v) for v in tx],
    )
    grp_flag = resolve_cli_flag(["stats", "compare"], ["--group", "--group-col"], cwd=tmp_path)
    val_flag = resolve_cli_flag(["stats", "compare"], ["--value", "--value-col"], cwd=tmp_path)
    meth_flag = resolve_cli_flag(["stats", "compare"], ["--method", "--test"], cwd=tmp_path)
    m_welch = resolve_stats_method("compare", ["welch", "welch_t", "welch-t"], cwd=tmp_path)

    payload = run_scifig_cli(
        ["stats", "compare", str(skew_tsv), grp_flag, "group", val_flag, "value", meth_flag, m_welch],
        cwd=tmp_path,
    ).assert_ok()
    validate_stats_json_payload(payload, repo_root=repo_root)

    comp = find_comparison(payload, "Ctrl", "Tx")
    reported_method = str(first_not_none(comp.get("method"), payload.get("method"), "")).lower()
    assert "welch" in reported_method, f"Requested Welch t-test was switched to {reported_method!r}!"
    assert "mann" not in reported_method and "whitney" not in reported_method
    assert abs(float(comp["statistic"])) == pytest.approx(expected_welch_t_abs, abs=1e-4), (
        f"Statistic {comp['statistic']} does not match closed-form Welch |t|={expected_welch_t_abs:.6f}"
    )

    # (b) Contract declaring normality_gate_used: true triggers audit warning & fails --strict
    contract = new_contract(
        "fig_sii03_normgate",
        purpose="manuscript",
        claim="Test selection must not be gated solely on Shapiro-Wilk normality p-value.",
    )
    contract["statistics"] = {
        "experimental_unit": "mouse",
        "error_bar_type": "SD",
        "tests_declared": ["mann_whitney"],
        "annotation_style": "explicit_p",
        "domain_context": "experimental",
        "normality_gate_used": True,
    }
    rep = audit_statistics_contract(contract, project_root=tmp_path)
    assert any(f["severity"] in ("warning", "error") for f in rep["findings"]), (
        f"Expected finding for normality_gate_used=True: {rep!r}"
    )
    c_path = save_contract(contract, tmp_path / "sii03_normgate.yaml")
    assert run_scifig_cli(["audit", "--contract", str(c_path), "--strict"], cwd=tmp_path).returncode == 2


# ---------------------------------------------------------------------------
# SII-04: Full statistical provenance & SHA-256 tamper drift detection
# ---------------------------------------------------------------------------


def test_sii04_full_statistical_provenance_and_drift(repo_root: Path, tmp_path: Path) -> None:
    """SII-04: Multi-group stats.json captures full provenance; 1-byte tamper breaks audit & repro-check (exit 2)."""
    from scifig.contract import new_contract, save_contract
    from scifig.qc import audit_statistics_contract

    o4 = ORACLE_O4_OMNIBUS_POSTHOC
    anova_rows = [(g, v) for g, vals in o4["anova"]["groups"].items() for v in vals]
    data_tsv = write_tsv(tmp_path / "sii04_anova.tsv", ["group", "value"], anova_rows)
    stats_path = tmp_path / "sii04_stats.json"

    grp_flag = resolve_cli_flag(["stats", "compare"], ["--group", "--group-col"], cwd=tmp_path)
    val_flag = resolve_cli_flag(["stats", "compare"], ["--value", "--value-col"], cwd=tmp_path)
    meth_flag = resolve_cli_flag(["stats", "compare"], ["--method", "--test"], cwd=tmp_path)
    ph_flag = resolve_cli_flag(["stats", "compare"], ["--posthoc", "--post-hoc"], cwd=tmp_path)
    m_anova = resolve_stats_method("compare", ["anova", "oneway_anova"], cwd=tmp_path)
    m_tukey = resolve_stats_method("compare", ["tukey", "tukey_hsd", "tukey-hsd"], cwd=tmp_path)

    payload = run_scifig_cli(
        [
            "stats", "compare", str(data_tsv),
            grp_flag, "group", val_flag, "value",
            meth_flag, m_anova, ph_flag, m_tukey,
            "--out", str(stats_path),
        ],
        cwd=tmp_path,
    ).assert_ok()
    validate_stats_json_payload(payload, repo_root=repo_root)

    # (a) Full provenance fields populated
    assert isinstance(payload["engine"].get("name"), str) and payload["engine"]["name"].strip()
    assert isinstance(payload["engine"].get("version"), str) and payload["engine"]["version"].strip()
    ss = payload.get("sample_sizes") or {}
    npg = ss.get("n_per_group")
    total_n = first_not_none(ss.get("total_n"), ss.get("evaluable_n"))
    assert npg is not None or total_n is not None, (
        f"sample_sizes must record n_per_group and/or total_n/evaluable_n: {ss!r}"
    )
    if npg is not None:
        assert isinstance(npg, dict), f"sample_sizes.n_per_group must be a dict, got {npg!r}"
        normalized_npg = {str(k): int(v) for k, v in npg.items()}
        assert normalized_npg == {"Ctrl": 4, "Low": 4, "High": 4}, (
            f"Expected n_per_group={{'Ctrl': 4, 'Low': 4, 'High': 4}}, got {normalized_npg!r}"
        )
        assert sum(normalized_npg.values()) == 12
    if total_n is not None:
        assert int(total_n) == 12, f"Expected total_n/evaluable_n == 12, got {total_n!r}"
    assert isinstance(payload.get("parameters"), dict) and len(payload["parameters"]) >= 1
    assert payload.get("omnibus") and payload["omnibus"].get("effect_size") is not None
    assert len(payload["comparisons"]) == 3
    for comp in payload["comparisons"]:
        assert comp.get("p_raw") is not None and comp.get("p_adjusted") is not None
        assert comp.get("effect_size") is not None
        assert comp.get("ci_lower") is not None and comp.get("ci_upper") is not None

    # (b) Wire stats.json + SHA-256 into contract & manifest -> audit & repro-check pass
    stats_hash = sha256_file(stats_path)
    out_pdf = tmp_path / "sii04_fig.pdf"
    out_pdf.write_bytes(b"%PDF-1.4\n%stub\n%%EOF\n")

    contract = new_contract(
        "fig_sii04_prov",
        purpose="manuscript",
        claim="High dose significantly elevates response vs Control and Low dose.",
    )
    contract["statistics"] = {
        "stats_file": stats_path.name,
        "stats_sha256": stats_hash,
        "experimental_unit": "sample",
        "paired": False,
        "replicate_structure": "independent",
        "error_bar_type": "CI95",
        "tests_declared": ["oneway_anova", "tukey_hsd"],
        "multiple_testing_correction": "tukey",
        "annotation_style": "explicit_p",
        "domain_context": "experimental",
        "normality_gate_used": False,
    }
    contract_path = save_contract(contract, tmp_path / "sii04_contract.yaml")
    manifest_path = tmp_path / "sii04_manifest.json"

    run_scifig_cli(
        [
            "manifest", str(contract_path),
            "--renderer", "matplotlib",
            "--input", str(data_tsv),
            "--stats", str(stats_path),
            "--output", str(out_pdf),
            "--project-root", str(tmp_path),
            "--write", str(manifest_path),
        ],
        cwd=tmp_path,
    ).assert_ok()

    rep_ok = audit_statistics_contract(contract, project_root=tmp_path)
    assert not [f for f in rep_ok["findings"] if f["severity"] in ("error", "warning")], (
        f"Untampered stats contract should pass cleanly: {rep_ok!r}"
    )
    repro_ok = run_scifig_cli(
        ["repro-check", str(manifest_path), "--project-root", str(tmp_path)],
        cwd=tmp_path,
    ).assert_ok()
    assert repro_ok["ok"] is True

    # (c) Tamper a JSON field of stats.json -> breaks BOTH raw file SHA-256 and canonical_stats_sha256
    tampered_payload = json.loads(stats_path.read_text(encoding="utf-8"))
    orig_id = tampered_payload["analysis_id"]
    tampered_payload["analysis_id"] = f"{orig_id}_tampered"
    stats_path.write_text(
        json.dumps(tampered_payload, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )

    rep_tamper = audit_statistics_contract(contract, project_root=tmp_path)
    assert any(f["severity"] == "error" for f in rep_tamper["findings"]), (
        f"Tampered stats.json must trigger severity='error' in audit_statistics_contract: {rep_tamper!r}"
    )

    repro_fail = run_scifig_cli(
        ["repro-check", str(manifest_path), "--project-root", str(tmp_path)],
        cwd=tmp_path,
    )
    assert repro_fail.returncode == 2
    fail_json = repro_fail.json_stdout()
    assert fail_json["ok"] is False and fail_json["reasons"]

    audit_fail = run_scifig_cli(["audit", "--contract", str(contract_path)], cwd=tmp_path)
    assert audit_fail.returncode == 2


# ---------------------------------------------------------------------------
# SII-05: Zero fabricated significance brackets or p-values
# ---------------------------------------------------------------------------


def test_sii05_zero_fabricated_brackets_or_pvalues(tmp_path: Path) -> None:
    """SII-05: add_stat_brackets rejects non-finite/missing/string p-values, unmapped groups, empty payloads; KM draws no p."""
    import matplotlib.pyplot as plt

    from scifig.plots import add_stat_brackets
    from scifig.template_plots import render_template

    # (a) Non-numeric / missing / non-finite p-values -> ValueError
    for bad_p in (None, float("nan"), float("inf"), "***"):
        fig, ax = plt.subplots()
        try:
            ax.bar([0, 1], [4.0, 7.0])
            ax.set_xticks([0, 1], ["Ctrl", "Tx"])
            payload = {
                "schema_version": 1,
                "analysis_id": "sii05_bad_p",
                "method": "welch_t",
                "engine": {"name": "scipy", "version": "1.14.0"},
                "comparisons": [
                    {
                        "group1": "Ctrl",
                        "group2": "Tx",
                        "method": "welch_t",
                        "statistic": 2.5,
                        "p_raw": bad_p,
                        "p_adjusted": bad_p,
                    }
                ],
            }
            with pytest.raises(ValueError):
                add_stat_brackets(ax, payload)
        finally:
            plt.close(fig)

    # (b) Unmapped group name not on axis -> ValueError
    fig_u, ax_u = plt.subplots()
    try:
        ax_u.bar([0, 1], [4.0, 7.0])
        ax_u.set_xticks([0, 1], ["Ctrl", "Tx"])
        unmapped = {
            "schema_version": 1,
            "analysis_id": "sii05_unmapped",
            "method": "welch_t",
            "engine": {"name": "scipy", "version": "1.14.0"},
            "comparisons": [
                {
                    "group1": "Ctrl",
                    "group2": "GhostGroup",
                    "method": "welch_t",
                    "statistic": 3.0,
                    "p_raw": 0.01,
                    "p_adjusted": 0.01,
                }
            ],
        }
        with pytest.raises(ValueError):
            add_stat_brackets(ax_u, unmapped)
    finally:
        plt.close(fig_u)

    # (c) Empty / non-dict / missing-comparisons payloads -> ValueError
    for bad_payload in (None, "not_a_dict", 42, {}, {"comparisons": []}):
        fig_e, ax_e = plt.subplots()
        try:
            ax_e.bar([0, 1], [4.0, 7.0])
            ax_e.set_xticks([0, 1], ["Ctrl", "Tx"])
            with pytest.raises((ValueError, TypeError)):
                add_stat_brackets(ax_e, bad_payload)  # type: ignore[arg-type]
        finally:
            plt.close(fig_e)

    # (d) Kaplan-Meier without stats.json never prints a p-value
    o10 = ORACLE_O10_SURVIVAL
    km_rows = [("A", t, e) for t, e in o10["group_a"]] + [("B", t, e) for t, e in o10["group_b"]]
    km_tsv = write_tsv(tmp_path / "sii05_km.tsv", ["group", "duration", "event"], km_rows)
    km_pdf = tmp_path / "sii05_km.pdf"
    render_template("kaplan-meier", km_tsv, km_pdf)
    assert_valid_pdf(km_pdf)
    km_txt = extract_pdf_text(km_pdf).lower()
    assert "p =" not in km_txt and "p <" not in km_txt and "p=" not in km_txt and "p<" not in km_txt


# ---------------------------------------------------------------------------
# SII-06: Nature / NEJM p-value policy enforcement
# ---------------------------------------------------------------------------


def test_sii06_nature_nejm_pvalue_policy_enforcement(tmp_path: Path) -> None:
    """SII-06: Default brackets use explicit p; survival/oncology reject stars in both plot API & contract audit."""
    import matplotlib.pyplot as plt

    from scifig.contract import ContractValidationError, new_contract, validate_contract
    from scifig.plots import add_stat_brackets
    from scifig.qc import audit_statistics_contract

    payload = {
        "schema_version": 1,
        "analysis_id": "sii06_policy_001",
        "method": "tukey_hsd",
        "engine": {"name": "scipy", "version": "1.14.0"},
        "comparisons": [
            {
                "group1": "Ctrl",
                "group2": "Low",
                "method": "tukey",
                "statistic": 2.8,
                "p_raw": 0.012,
                "p_adjusted": 0.012,
                "significant": True,
                "alpha": 0.05,
                "n1": 10,
                "n2": 10,
            },
            {
                "group1": "Ctrl",
                "group2": "High",
                "method": "tukey",
                "statistic": 6.4,
                "p_raw": 0.00005,
                "p_adjusted": 0.0001,
                "significant": True,
                "alpha": 0.05,
                "n1": 10,
                "n2": 10,
            },
        ],
    }

    # (a) Default add_stat_brackets uses explicit Nature/NEJM p-values, never star-only
    fig, ax = plt.subplots(figsize=(5.5, 4.2))
    try:
        ax.bar([0, 1, 2], [4.0, 6.0, 9.0])
        ax.set_xticks([0, 1, 2], ["Ctrl", "Low", "High"])
        add_stat_brackets(ax, payload)
        assert_no_bracket_overlap(ax, min_brackets=2)
        assert_y_headroom_contains_brackets(ax)
        joined = " | ".join(extract_axes_texts(ax))
        assert "0.012" in joined and "< 0.001" in joined
        assert "*" not in joined
    finally:
        plt.close(fig)

    # (b) survival & oncology reject style="stars" at runtime
    for ctx in ("survival", "oncology"):
        fig_f, ax_f = plt.subplots()
        try:
            ax_f.bar([0, 1, 2], [4.0, 6.0, 9.0])
            ax_f.set_xticks([0, 1, 2], ["Ctrl", "Low", "High"])
            with pytest.raises(ValueError):
                add_stat_brackets(ax_f, payload, domain_context=ctx, style="stars")
        finally:
            plt.close(fig_f)

    # (c) Contract validation & audit reject domain_context in {"oncology", "survival"} with annotation_style="stars"
    for ctx in ("oncology", "survival"):
        contract = new_contract(
            f"fig_sii06_{ctx}_stars",
            purpose="manuscript",
            claim="Survival/oncology figures must use explicit p-values rather than star-only notation.",
        )
        contract["statistics"] = {
            "experimental_unit": "patient",
            "error_bar_type": "CI95",
            "tests_declared": ["logrank"],
            "domain_context": ctx,
            "annotation_style": "stars",
            "normality_gate_used": False,
        }
        with pytest.raises(ContractValidationError):
            validate_contract(contract)

        rep = audit_statistics_contract(contract, project_root=tmp_path)
        assert any(f["severity"] in ("warning", "error") for f in rep["findings"]), (
            f"Expected policy finding for domain_context={ctx!r} + annotation_style='stars': {rep!r}"
        )

        # Write deliberately policy-violating contract raw to disk (bypassing save_contract validation)
        # so `scifig audit --contract ... --strict` executes in subprocess and exits 2.
        c_path = tmp_path / f"sii06_{ctx}_stars.json"
        c_path.write_text(json.dumps(contract, indent=2) + "\n", encoding="utf-8")
        assert run_scifig_cli(["audit", "--contract", str(c_path), "--strict"], cwd=tmp_path).returncode == 2


# ---------------------------------------------------------------------------
# SII-07: Genomics missingness, padj==0 capping, rasterization, lambda_GC & enrichment guards
# ---------------------------------------------------------------------------


def test_sii07_genomics_missingness_and_numerical_hygiene() -> None:
    """SII-07: End-to-end genomics hygiene across Volcano, MA, Manhattan, QQ (lambda_GC), and Enrichment."""
    import matplotlib.pyplot as plt
    import numpy as np
    from matplotlib.collections import PathCollection

    from scifig.plots import (
        make_enrichment_dotplot,
        make_ma_plot,
        make_manhattan_plot,
        make_qq_plot,
        make_volcano_plot,
    )

    # (a) Volcano & MA: 3 NA, 2 padj==0.0, 15 valid -> evaluable_n=17, na_excluded_n=3, zero_padj_capped_n=2
    de_rows: list[dict[str, Any]] = [
        {"gene": "NA1", "log2FoldChange": 0.2, "padj": None, "baseMean": 10.0},
        {"gene": "NA2", "log2FoldChange": -0.3, "padj": None, "baseMean": 15.0},
        {"gene": "NA3", "log2FoldChange": 0.8, "padj": float("nan"), "baseMean": 8.0},
        {"gene": "Z1", "log2FoldChange": 3.5, "padj": 0.0, "baseMean": 2000.0},
        {"gene": "Z2", "log2FoldChange": -3.2, "padj": 0.0, "baseMean": 1600.0},
    ]
    for i in range(1, 16):
        de_rows.append({
            "gene": f"G{i}",
            "log2FoldChange": 2.2 if i <= 5 else (-1.8 if i <= 10 else 0.1),
            "padj": 1e-4 if i <= 10 else 0.6,
            "baseMean": 50.0 * i,
        })

    fig_v, ax_v = plt.subplots()
    try:
        meta_v = call_with_supported_kwargs(make_volcano_plot, ax_v, de_rows, preset="deseq2")
        assert isinstance(meta_v, dict), f"make_volcano_plot must return metadata dict, got {meta_v!r}"
        assert meta_v["na_excluded_n"] == 3
        assert meta_v["evaluable_n"] == 17
        assert meta_v["zero_padj_capped_n"] == 2
        v_colls = [c for c in ax_v.collections if isinstance(c, PathCollection) and len(c.get_offsets()) > 0]
        assert v_colls
        v_offs = np.vstack([c.get_offsets() for c in v_colls])
        assert len(v_offs) == 17 and np.all(np.isfinite(v_offs))
        unique_v_shapes = {
            tuple(np.round(p.vertices.flatten(), 3).tolist())
            for c in v_colls
            for p in c.get_paths()
        }
        assert len(unique_v_shapes) >= 2, (
            "Volcano capped padj==0.0 points must use a distinct marker shape "
            f"(found {len(unique_v_shapes)} unique path shape(s))"
        )
    finally:
        plt.close(fig_v)

    fig_ma, ax_ma = plt.subplots()
    try:
        meta_ma = call_with_supported_kwargs(make_ma_plot, ax_ma, de_rows, preset="deseq2")
        assert isinstance(meta_ma, dict), (
            f"make_ma_plot must return metadata dict, got {type(meta_ma).__name__}: {meta_ma!r}"
        )
        assert meta_ma["na_excluded_n"] == 3
        assert meta_ma["evaluable_n"] == 17
        ma_colls = [c for c in ax_ma.collections if isinstance(c, PathCollection) and len(c.get_offsets()) > 0]
        assert ma_colls
        ma_offs = np.vstack([c.get_offsets() for c in ma_colls])
        assert len(ma_offs) == 17 and np.all(np.isfinite(ma_offs))
    finally:
        plt.close(fig_ma)

    # (b) Dense Manhattan (>5000 pts) + 5 NA + 2 p==0.0 -> rasterized cloud, vector axes, finite coords
    rng = np.random.default_rng(707)
    gwas_rows = [
        {"snp": f"rs{i}", "chr": f"chr{(i % 22) + 1}", "pos": (i // 22 + 1) * 40_000, "p": float(rng.uniform(1e-4, 1.0))}
        for i in range(6000)
    ]
    gwas_rows.extend({"snp": f"rs_na_{j}", "chr": "chr1", "pos": 80_000_000 + j * 100, "p": None} for j in range(5))
    gwas_rows.extend({"snp": f"rs_z_{j}", "chr": "chr2", "pos": 20_000_000 + j * 100, "p": 0.0} for j in range(2))

    fig_man, ax_man = plt.subplots(figsize=(7.5, 3.4))
    try:
        meta_man = call_with_supported_kwargs(make_manhattan_plot, ax_man, gwas_rows)
        assert_dense_scatter_rasterized_vector_axes(ax_man, min_points=5000)
        assert meta_man["na_excluded_n"] == 5
        assert meta_man["zero_p_capped_n"] == 2
        man_colls = [c for c in ax_man.collections if isinstance(c, PathCollection) and len(c.get_offsets()) > 0]
        assert man_colls
        man_offs = np.vstack([c.get_offsets() for c in man_colls])
        assert len(man_offs) == 6002 and np.all(np.isfinite(man_offs))
    finally:
        plt.close(fig_man)

    # (c) QQ plot annotates finite lambda_GC matching Oracle O12 (1.00 uniform & 1.50 inflated) + dense rasterization
    o12 = ORACLE_O12_GENOMICS
    for key, expected_lam, tol in (
        ("qq_uniform_p", o12["qq_uniform_lambda_gc"], 0.02),
        ("qq_inflated_p", o12["qq_inflated_lambda_gc"], 0.03),
    ):
        fig_q, ax_q = plt.subplots()
        try:
            meta_q = call_with_supported_kwargs(make_qq_plot, ax_q, o12[key])
            assert float(meta_q["lambda_gc"]) == pytest.approx(expected_lam, abs=tol)
            q_txt = " | ".join(extract_axes_texts(ax_q)).lower()
            assert "lambda" in q_txt or "λ" in q_txt
        finally:
            plt.close(fig_q)

    fig_qd, ax_qd = plt.subplots()
    try:
        meta_qd = call_with_supported_kwargs(make_qq_plot, ax_qd, [r["p"] for r in gwas_rows])
        assert_dense_scatter_rasterized_vector_axes(ax_qd, min_points=5000)
        assert meta_qd["na_excluded_n"] == 5
        assert meta_qd["zero_p_capped_n"] == 2
    finally:
        plt.close(fig_qd)

    # (d) Enrichment dotplot rejects count <= 0, padj < 0, and padj > 1 with ValueError
    bad_enrich_cases = [
        [{"term": "PathA", "ratio": 0.25, "count": 0, "padj": 0.01}],
        [{"term": "PathA", "ratio": 0.25, "count": -3, "padj": 0.01}],
        [{"term": "PathA", "ratio": 0.25, "count": 10, "padj": -0.05}],
        [{"term": "PathA", "ratio": 0.25, "count": 10, "padj": 1.2}],
    ]
    for bad_rows in bad_enrich_cases:
        fig_e, ax_e = plt.subplots()
        try:
            with pytest.raises(ValueError):
                call_with_supported_kwargs(make_enrichment_dotplot, ax_e, bad_rows)
        finally:
            plt.close(fig_e)


# ---------------------------------------------------------------------------
# CR-01: Clean-room zero GPL imports, vendoring, or forbidden dependencies
# ---------------------------------------------------------------------------


_SILENT_INSTALL_RE = re.compile(
    r"\b(?:pip3?|uv\s+pip|conda|mamba)\s+install\b|\bensurepip\b",
    re.IGNORECASE,
)
_SILENT_EXEC_CALLEES: frozenset[str] = frozenset(
    {
        "subprocess.run",
        "subprocess.Popen",
        "subprocess.check_call",
        "subprocess.check_output",
        "subprocess.call",
        "os.system",
        "os.popen",
        "pip.main",
    }
)


def _ast_dotted_name(node: ast.AST) -> str:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        parent = _ast_dotted_name(node.value)
        return f"{parent}.{node.attr}" if parent else node.attr
    return ""


def _collect_module_import_aliases(tree: ast.AST) -> dict[str, str]:
    """Map local imported names/aliases to fully qualified module or symbol paths."""
    aliases: dict[str, str] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.asname:
                    aliases[alias.asname] = alias.name
                else:
                    root = alias.name.split(".")[0]
                    aliases[root] = root
        elif isinstance(node, ast.ImportFrom) and node.module:
            for alias in node.names:
                if alias.name == "*":
                    continue
                bound = alias.asname or alias.name
                aliases[bound] = f"{node.module}.{alias.name}"
    return aliases


def _resolve_ast_callee(func_node: ast.AST, aliases: dict[str, str]) -> str:
    raw = _ast_dotted_name(func_node)
    if not raw:
        return ""
    parts = raw.split(".")
    if parts[0] in aliases:
        parts[0] = aliases[parts[0]]
    return ".".join(parts)


def _assert_no_silent_installs_in_src(repo_root: Path) -> None:
    """Alias-aware AST scan detecting silent pip/uv/conda/mamba/ensurepip installs in src/scifig/."""
    src_root = repo_root / "src" / "scifig"
    violations: list[str] = []
    for py_path in sorted(src_root.rglob("*.py")):
        tree = ast.parse(py_path.read_text(encoding="utf-8"), filename=str(py_path))
        aliases = _collect_module_import_aliases(tree)
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            callee = _resolve_ast_callee(node.func, aliases)
            is_pip_api = callee == "pip.main" or callee.startswith("pip.")
            is_ensurepip = callee == "ensurepip.bootstrap" or callee.startswith("ensurepip.")
            if callee not in _SILENT_EXEC_CALLEES and not is_pip_api and not is_ensurepip:
                continue
            lits = [
                sub.value
                for sub in ast.walk(node)
                if isinstance(sub, ast.Constant) and isinstance(sub.value, str)
            ]
            joined = " ".join(lits)
            lower_lits = [s.lower() for s in lits]
            has_split_install = "install" in lower_lits and any(
                tok in lower_lits for tok in ("pip", "pip3", "uv", "conda", "mamba")
            )
            if (
                is_ensurepip
                or (is_pip_api and ("install" in lower_lits or _SILENT_INSTALL_RE.search(joined)))
                or _SILENT_INSTALL_RE.search(joined)
                or has_split_install
            ):
                violations.append(f"{py_path.relative_to(repo_root)}:{node.lineno}: {callee}({joined!r})")

    assert not violations, "Found forbidden silent package installation call(s):\n" + "\n".join(violations)


def test_cr01_clean_room_zero_gpl_imports_or_vendoring(repo_root: Path) -> None:
    """CR-01: Zero GPL boilerplate, zero forbidden imports/deps (incl. rpy2) in src/scifig, styles, pyproject.toml."""
    assert_clean_room_source(repo_root)

    forbidden_tokens = (
        "prism-plot",
        "prism_plot",
        "ggprism",
        "ggpubr",
        "tidyplots",
        "statannotations",
        "statannot",
        "rpy2",
    )

    # Verify pyproject.toml core & optional dependencies contain zero forbidden packages
    pyproject = tomllib.loads((repo_root / "pyproject.toml").read_text(encoding="utf-8"))
    project = pyproject["project"]
    all_deps: list[str] = list(project["dependencies"])
    assert all_deps, "pyproject.toml [project].dependencies must be non-empty"
    for extra_deps in (project.get("optional-dependencies") or {}).values():
        all_deps.extend(extra_deps)
    deps_lower = [d.lower() for d in all_deps]
    for dep in deps_lower:
        for bad in forbidden_tokens:
            assert bad not in dep, f"Forbidden dependency {bad!r} found in pyproject.toml: {dep!r}"

    # Verify zero static or dynamic forbidden imports anywhere in src/scifig/
    forbidden_roots = {
        "prism_plot",
        "ggprism",
        "ggpubr",
        "tidyplots",
        "statannotations",
        "statannot",
        "rpy2",
    }
    src_root = repo_root / "src" / "scifig"
    for py_path in sorted(src_root.rglob("*.py")):
        tree = ast.parse(py_path.read_text(encoding="utf-8"), filename=str(py_path))
        aliases = _collect_module_import_aliases(tree)
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    root_mod = alias.name.split(".")[0]
                    assert root_mod not in forbidden_roots, (
                        f"Forbidden import {alias.name!r} in {py_path}:{node.lineno}"
                    )
            elif isinstance(node, ast.ImportFrom) and node.module:
                root_mod = node.module.split(".")[0]
                assert root_mod not in forbidden_roots, (
                    f"Forbidden from-import {node.module!r} in {py_path}:{node.lineno}"
                )
            elif isinstance(node, ast.Call):
                callee = _resolve_ast_callee(node.func, aliases)
                if callee in ("importlib.import_module", "__import__", "builtins.__import__") and node.args:
                    first_arg = node.args[0]
                    if isinstance(first_arg, ast.Constant) and isinstance(first_arg.value, str):
                        root_mod = first_arg.value.split(".")[0]
                        assert root_mod not in forbidden_roots, (
                            f"Forbidden dynamic import {first_arg.value!r} in {py_path}:{node.lineno}"
                        )

    _assert_no_silent_installs_in_src(repo_root)


# ---------------------------------------------------------------------------
# CR-02: Clean-room attribution documentation present
# ---------------------------------------------------------------------------


def test_cr02_clean_room_attribution_docs_present(repo_root: Path) -> None:
    """CR-02: REFERENCE_SOURCES.md & LICENSES_AND_ASSETS.md document clean-room boundaries for all 6 references."""
    ref_path = repo_root / "docs" / "REFERENCE_SOURCES.md"
    lic_path = repo_root / "docs" / "LICENSES_AND_ASSETS.md"
    assert ref_path.exists(), f"Missing {ref_path}"
    assert lic_path.exists(), f"Missing {lic_path}"

    ref_text = ref_path.read_text(encoding="utf-8")
    lic_text = lic_path.read_text(encoding="utf-8")
    assert len(ref_text.strip()) > 100
    assert len(lic_text.strip()) > 100

    combined = (ref_text + "\n" + lic_text).lower()
    for upstream in ("prism-plot", "ggprism", "ggpubr", "tidyplots", "statannotations", "figures4papers"):
        assert upstream in combined, (
            f"Missing attribution / clean-room entry for {upstream!r} in REFERENCE_SOURCES.md / LICENSES_AND_ASSETS.md"
        )

    assert re.search(r"gpl[^\n]*(?:3\.0|3)", combined), (
        "Missing GPL-3.0 boundary documentation (for ggprism) in attribution docs"
    )
    assert re.search(r"gpl[^\n]*(?:2\.0|2)", combined), (
        "Missing GPL-2.0 boundary documentation (for ggpubr) in attribution docs"
    )
    assert any(tok in combined for tok in ("clean-room", "clean room", "not copy", "without copying", "reimplement")), (
        "Attribution docs must explicitly state clean-room / non-copying policy"
    )


# ---------------------------------------------------------------------------
# CR-03: Zero silent package installs in registry policy & Python runtime code
# ---------------------------------------------------------------------------


def test_cr03_no_silent_package_installs(repo_root: Path) -> None:
    """CR-03: Render registry & mirror enforce install_dependencies_silently=False; zero pip/uv/conda install calls."""
    for reg_path in (
        repo_root / "assets" / "render_registry.json",
        repo_root / "src" / "scifig" / "resources" / "render_registry.json",
    ):
        assert reg_path.exists(), f"Missing render registry file: {reg_path}"
        reg_data = json.loads(reg_path.read_text(encoding="utf-8"))
        policy = reg_data.get("policy")
        assert isinstance(policy, dict), f"Missing policy block in {reg_path}"
        assert policy.get("install_dependencies_silently") is False, (
            f"Expected policy.install_dependencies_silently is False in {reg_path}, got {policy!r}"
        )

    _assert_no_silent_installs_in_src(repo_root)
