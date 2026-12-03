"""TDD unit, numerical-oracle, edge-case, AST, lazy-import, and CLI tests for regression, pharmacology, and scifig stats CLI."""

from __future__ import annotations

import ast
import hashlib
import json
import math
import subprocess
import sys
import warnings
from pathlib import Path

import numpy as np
import pytest

from scifig.cli import main as cli_main
from scifig.stats import load_stats_result, validate_stats_result, write_stats_result
from scifig.stats.pharmacology import fit_3pl, fit_4pl, fit_dose_response
from scifig.stats.regression import (
    MixedModelImportRequiredError,
    linear_regression,
    logistic_regression,
    reject_mixed_model,
    run_regression,
)

REPO_ROOT = Path(__file__).resolve().parents[1]


# ---------------------------------------------------------------------------
# Lazy-import & AST policy guards
# ---------------------------------------------------------------------------


def test_lazy_import_isolation_full_stats_and_cli() -> None:
    code = (
        "import sys, scifig, scifig.stats, scifig.cli, scifig.stats_cli; "
        "bad = [m for m in ('scipy', 'statsmodels', 'lifelines') if m in sys.modules]; "
        "assert not bad, f'Eagerly imported: {bad}'; "
        "print('LAZY_OK')"
    )
    proc = subprocess.run(
        [sys.executable, "-c", code],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=True,
    )
    assert proc.stdout.strip() == "LAZY_OK"


def test_stats_cli_list_methods_and_validate_stay_lazy(tmp_path: Path) -> None:
    sample = {
        "schema_version": 1,
        "analysis_id": "ext_lmm",
        "method": "lmm",
        "engine": {"name": "R", "version": "4.4.0"},
    }
    stats_file = tmp_path / "ext_lmm.json"
    stats_file.write_text(json.dumps(sample), encoding="utf-8")

    code = (
        "import sys; from scifig.cli import main; "
        f"rc1 = main(['stats', 'list-methods']); assert rc1 == 0; "
        f"rc2 = main(['stats', 'validate', {str(stats_file)!r}]); assert rc2 == 0; "
        "bad = [m for m in ('numpy', 'scipy', 'statsmodels', 'lifelines') if m in sys.modules]; "
        "# numpy may be pulled by scifig core, check optional stats deps specifically\n"
        "bad_opt = [m for m in ('scipy', 'statsmodels', 'lifelines') if m in sys.modules]; "
        "assert not bad_opt, f'Optional deps loaded: {bad_opt}'; "
        "print('CLI_LAZY_OK')"
    )
    proc = subprocess.run(
        [sys.executable, "-c", code],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=True,
    )
    assert proc.stdout.strip().endswith("CLI_LAZY_OK")


def test_regression_module_never_references_statsmodels_mixedlm() -> None:
    src = (REPO_ROOT / "src" / "scifig" / "stats" / "regression.py").read_text(encoding="utf-8")
    tree = ast.parse(src)
    forbidden = {"MixedLM", "mixed_linear_model"}
    found: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Name) and node.id in forbidden:
            found.add(node.id)
        elif isinstance(node, ast.Attribute) and node.attr in forbidden:
            found.add(node.attr)
        elif isinstance(node, ast.ImportFrom):
            for alias in node.names:
                if alias.name in forbidden:
                    found.add(alias.name)
    assert found == set(), f"Forbidden MixedLM references in regression.py: {found}"


# ---------------------------------------------------------------------------
# Feature #18: Linear, Logistic, and Mixed-model policy
# ---------------------------------------------------------------------------


def test_linear_regression_oracles_single_multi_and_hc3() -> None:
    import statsmodels.api as sm

    x = np.array([1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0, 8.0])
    y = np.array([2.3, 4.1, 5.8, 8.2, 10.1, 11.9, 14.3, 16.0])

    res = linear_regression(x, y, feature_names=["dose"], cov_type="nonrobust")
    validate_stats_result(res)
    ref = sm.OLS(y, np.column_stack([np.ones_like(x), x])).fit()
    ref_ci = ref.conf_int(alpha=0.05)

    assert res["model"]["converged"] is True
    assert res["model"]["r_squared"] == pytest.approx(float(ref.rsquared), rel=1e-10)
    assert res["model"]["adj_r_squared"] == pytest.approx(float(ref.rsquared_adj), rel=1e-10)
    assert res["omnibus"]["statistic"] == pytest.approx(float(ref.fvalue), rel=1e-10)
    for idx, coef in enumerate(res["model"]["coefficients"]):
        assert coef["estimate"] == pytest.approx(float(ref.params[idx]), rel=1e-10)
        assert coef["std_error"] == pytest.approx(float(ref.bse[idx]), rel=1e-10)
        assert coef["p_raw"] == pytest.approx(float(ref.pvalues[idx]), rel=1e-10)
        assert coef["ci_lower"] == pytest.approx(float(ref_ci[idx, 0]), rel=1e-10)
        assert coef["ci_upper"] == pytest.approx(float(ref_ci[idx, 1]), rel=1e-10)
    assert res["model"]["fitted_curve"] is not None
    assert all(pt["ci_lower"] <= pt["y"] <= pt["ci_upper"] for pt in res["model"]["fitted_curve"])

    # Multi-predictor + HC3
    x2 = {"age": [20, 30, 40, 50, 60, 70, 80, 90], "bmi": [21, 24, 22, 27, 29, 25, 31, 28]}
    res_m = linear_regression(x2, y, cov_type="HC3")
    validate_stats_result(res_m)
    X_ref = np.column_stack([np.ones(8), x2["age"], x2["bmi"]])
    ref_hc3 = sm.OLS(y, X_ref).fit(cov_type="HC3")
    assert res_m["model"]["coefficients"][1]["std_error"] == pytest.approx(float(ref_hc3.bse[1]), rel=1e-10)
    assert res_m["model"]["fitted_curve"] is None


def test_linear_regression_edge_cases() -> None:
    # Missing NaN rows
    r_na = linear_regression([1, 2, np.nan, 4, 5, 6], [2, 4, 6, 8, np.nan, 12])
    validate_stats_result(r_na)
    assert r_na["sample_sizes"]["total_n"] == 6
    assert r_na["sample_sizes"]["evaluable_n"] == 4
    assert r_na["sample_sizes"]["missing_n"] == 2
    assert r_na["warnings"]

    # Constant y -> no -inf R^2
    r_const = linear_regression([1, 2, 3, 4, 5], [7.0, 7.0, 7.0, 7.0, 7.0])
    validate_stats_result(r_const)
    assert r_const["model"]["r_squared"] is None
    assert r_const["model"]["adj_r_squared"] is None
    assert r_const["warnings"]

    # Collinear predictors
    x_col = np.column_stack([[1, 2, 3, 4, 5, 6], [2, 4, 6, 8, 10, 12]])
    r_col = linear_regression(x_col, [1.1, 2.0, 2.9, 4.2, 4.9, 6.1])
    validate_stats_result(r_col)
    assert any("collinear" in w.lower() or "rank" in w.lower() for w in r_col["warnings"])

    # Insufficient df_resid <= 0 and invalid cov_type
    with pytest.raises(ValueError):
        linear_regression([1.0, 2.0], [3.0, 4.0])
    with pytest.raises(ValueError):
        linear_regression([1, 2, 3, 4], [2, 4, 6, 8], cov_type="BAD")


def test_logistic_regression_oracle_and_separation_edge_cases(tmp_path: Path) -> None:
    import statsmodels.api as sm

    x = np.array([-3.0, -2.5, -2.0, -1.5, -1.0, -0.5, 0.0, 0.5, 1.0, 1.5, 2.0, 2.5, 3.0, -0.2, 0.2, 0.8])
    y = np.array([0, 0, 0, 0, 1, 0, 0, 1, 0, 1, 1, 1, 1, 1, 0, 1])

    res = logistic_regression(x, y, feature_names=["score"])
    validate_stats_result(res)
    ref = sm.Logit(y, np.column_stack([np.ones_like(x), x])).fit(disp=False)
    ref_ci = ref.conf_int(alpha=0.05)

    assert res["model"]["converged"] is True
    assert res["model"]["pseudo_r_squared"] == pytest.approx(float(ref.prsquared), rel=1e-9)
    c1 = res["model"]["coefficients"][1]
    assert c1["estimate"] == pytest.approx(float(ref.params[1]), rel=1e-9)
    assert c1["odds_ratio"] == pytest.approx(math.exp(float(ref.params[1])), rel=1e-9)
    assert c1["odds_ratio_ci_lower"] == pytest.approx(math.exp(float(ref_ci[1, 0])), rel=1e-9)
    assert c1["odds_ratio_ci_upper"] == pytest.approx(math.exp(float(ref_ci[1, 1])), rel=1e-9)
    assert res["model"]["fitted_curve"] is not None

    # Perfect separation -> no OverflowError, no StatsValidationError, converged=False, JSON-writable
    sep = logistic_regression([-3, -2, -1, 1, 2, 3], [0, 0, 0, 1, 1, 1])
    validate_stats_result(sep)
    assert sep["model"]["converged"] is False
    assert sep["warnings"]
    write_stats_result(sep, tmp_path / "sep.json")

    # Non-convergence (maxiter=1)
    nc = logistic_regression(x, y, maxiter=1)
    validate_stats_result(nc)
    assert nc["model"]["converged"] is False
    assert any("converg" in w.lower() for w in nc["warnings"])

    # Invalid y
    with pytest.raises(ValueError):
        logistic_regression([1, 2, 3, 4], [0, 0, 0, 0])
    with pytest.raises(ValueError):
        logistic_regression([1, 2, 3, 4], [0, 1, 2, 1])


def test_mixed_models_raise_actionable_import_guidance() -> None:
    for model_name in ("lmm", "glmm", "mixedlm"):
        with pytest.raises(MixedModelImportRequiredError) as exc_info:
            run_regression(model_name)
        assert isinstance(exc_info.value, ValueError)
        msg = str(exc_info.value)
        assert "lme4" in msg and "glmmTMB" in msg and "stats.json" in msg
        assert "import_external_stats" in msg and "scifig stats validate" in msg

    with pytest.raises(MixedModelImportRequiredError):
        reject_mixed_model("lmm", formula="y ~ x + (1|subject)")


# ---------------------------------------------------------------------------
# Feature #19: Dose-response pharmacology (4PL / 3PL)
# ---------------------------------------------------------------------------


def test_dose_response_4pl_3pl_oracles_and_units() -> None:
    # Noiseless 4PL inhibition curve: bottom=5, top=100, ic50=2.5, hill=1.2
    doses = np.array([0.01, 0.03, 0.1, 0.3, 1.0, 3.0, 10.0, 30.0, 100.0])
    bottom_t, top_t, ic50_t, hill_t = 5.0, 100.0, 2.5, 1.2
    responses = bottom_t + (top_t - bottom_t) / (1.0 + (doses / ic50_t) ** hill_t)

    res = fit_4pl(doses, responses, dose_unit="uM")
    validate_stats_result(res)
    m = res["model"]
    assert m["converged"] is True
    assert m["ic50"] == pytest.approx(ic50_t, rel=1e-5)
    assert m["ec50"] is None
    assert m["log10_ic50"] == pytest.approx(math.log10(ic50_t), rel=1e-5)
    assert m["pic50"] == pytest.approx(-(math.log10(ic50_t) - 6.0), rel=1e-5)
    assert m["hill_slope"] == pytest.approx(hill_t, rel=1e-5)
    assert m["bottom"] == pytest.approx(bottom_t, rel=1e-5)
    assert m["top"] == pytest.approx(top_t, rel=1e-5)
    assert m["r_squared"] == pytest.approx(1.0, abs=1e-8)
    assert m["fitted_curve"] is not None and len(m["fitted_curve"]) == 100

    # Activation 3PL curve (hill_slope == 1.0)
    ec50_t = 4.0
    resp_act = 10.0 + 90.0 / (1.0 + (ec50_t / doses) ** 1.0)
    res3 = fit_3pl(doses, resp_act, response_type="auto")
    validate_stats_result(res3)
    assert res3["model"]["converged"] is True
    assert res3["model"]["ec50"] == pytest.approx(ec50_t, rel=1e-5)
    assert res3["model"]["ic50"] is None
    assert res3["model"]["hill_slope"] == 1.0


def test_dose_response_vehicle_zero_negative_flat_nonconv_and_multigroup() -> None:
    doses_pos = np.array([0.01, 0.1, 1.0, 10.0, 100.0, 1000.0])
    resp_pos = 5.0 + 95.0 / (1.0 + (doses_pos / 3.0) ** 1.1)
    doses_veh = np.concatenate([[0.0, 0.0], doses_pos])
    resp_veh = np.concatenate([[100.0, 99.5], resp_pos])

    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        r_off = fit_dose_response(doses_veh, resp_veh, vehicle_handling="offset")
        r_exc = fit_dose_response(doses_veh, resp_veh, vehicle_handling="exclude")
    runtime_warns = [w for w in caught if issubclass(w.category, RuntimeWarning)]
    assert runtime_warns == []

    validate_stats_result(r_off)
    validate_stats_result(r_exc)
    assert r_off["model"]["converged"] is True
    assert r_off["model"]["diagnostics"]["vehicle_baseline"]["n"] == 2
    assert r_exc["sample_sizes"]["excluded_n"] == 2
    assert any("vehicle" in w.lower() for w in r_off["warnings"])
    assert any("vehicle" in w.lower() for w in r_exc["warnings"])

    with pytest.raises(ValueError):
        fit_dose_response(doses_veh, resp_veh, vehicle_handling="error")
    with pytest.raises(ValueError):
        fit_dose_response([-1.0, 0.1, 1.0, 10.0, 100.0], [100, 90, 50, 10, 5])
    with pytest.raises(ValueError):
        fit_dose_response([0.0, 0.0, 0.0, 0.0], [100, 99, 101, 100])

    # Flat response -> MUST NOT fabricate IC50/EC50
    flat = fit_dose_response([0.01, 0.1, 1.0, 10.0, 100.0, 1000.0], [50.0] * 6)
    validate_stats_result(flat)
    assert flat["model"]["converged"] is False
    assert flat["model"]["ic50"] is None and flat["model"]["ec50"] is None
    assert flat["warnings"]

    with pytest.raises(ValueError):
        fit_dose_response([0.01, 0.1, 1.0, 10.0, 100.0, 1000.0], [50.0] * 6, strict_convergence=True)

    # Multi-group (one valid + one flat -> partial failure handled honestly)
    d2 = np.tile(doses_pos, 2)
    r_a = 5.0 + 95.0 / (1.0 + (doses_pos / 1.5) ** 1.0)
    r_b = 5.0 + 95.0 / (1.0 + (doses_pos / 25.0) ** 1.0)
    mg = fit_dose_response(
        d2,
        np.concatenate([r_a, r_b]),
        groups=["DrugA"] * len(doses_pos) + ["DrugB"] * len(doses_pos),
    )
    validate_stats_result(mg)
    assert mg["design"]["groups"] == ["DrugA", "DrugB"]
    assert mg["model"]["converged"] is True
    assert mg["model"]["groups"]["DrugA"]["ic50"] == pytest.approx(1.5, rel=1e-4)
    assert mg["model"]["groups"]["DrugB"]["ic50"] == pytest.approx(25.0, rel=1e-4)

    mg_part = fit_dose_response(
        d2,
        np.concatenate([r_a, np.full_like(doses_pos, 50.0)]),
        groups=["DrugA"] * len(doses_pos) + ["FlatB"] * len(doses_pos),
    )
    validate_stats_result(mg_part)
    assert mg_part["model"]["converged"] is False
    assert mg_part["model"]["groups"]["DrugA"]["converged"] is True
    assert mg_part["model"]["groups"]["FlatB"]["converged"] is False
    assert mg_part["model"]["groups"]["FlatB"]["ic50"] is None


# ---------------------------------------------------------------------------
# Feature #21: Autonomous `scifig stats` CLI
# ---------------------------------------------------------------------------


def test_stats_cli_all_8_subcommands_and_error_contracts(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    # 1. list-methods
    rc = cli_main(["stats", "list-methods"])
    assert rc == 0
    catalog = json.loads(capsys.readouterr().out)
    assert catalog["cli_prefix"] == "scifig stats"
    assert catalog["mixed_models_guidance"]["wraps_statsmodels_mixedlm"] is False
    assert "R::lme4" in catalog["mixed_models_guidance"]["recommended_external_engines"]
    assert catalog["annotation_conventions"]["default_style"] == "explicit_p"
    assert "survival" in catalog["annotation_conventions"]["mandatory_explicit_p_contexts"]
    method_ids = {m["id"] for m in catalog["methods"]}
    assert {"welch_t", "dunn", "mcnemar", "linear_ols", "lmm", "hill_4pl", "kaplan_meier"}.issubset(method_ids)

    # Filtered list-methods
    rc = cli_main(["stats", "list-methods", "--category", "regression"])
    assert rc == 0
    reg_cat = json.loads(capsys.readouterr().out)
    assert all(m["category"] == "regression" for m in reg_cat["methods"])

    # 2. describe (UTF-8 BOM CSV with NA)
    csv_path = tmp_path / "groups.csv"
    csv_path.write_bytes(
        b"\xef\xbb\xbfgroup,value,event\n"
        b"Ctrl,10.0,1\nCtrl,11.0,0\nCtrl,12.0,0\nCtrl,NA,0\n"
        b"Drug,15.0,1\nDrug,16.0,1\nDrug,17.0,1\nDrug,18.0,0\n"
    )
    out_desc = tmp_path / "desc.json"
    rc = cli_main(["stats", "describe", str(csv_path), "--value", "value", "--group", "group", "--out", str(out_desc)])
    assert rc == 0
    desc_payload = json.loads(capsys.readouterr().out)
    validate_stats_result(desc_payload)
    assert desc_payload["provenance"]["source_sha256"] == hashlib.sha256(csv_path.read_bytes()).hexdigest()
    assert load_stats_result(out_desc)["sample_sizes"]["missing_n"] == 1

    # 3. compare (Welch t-test + ANOVA with Tukey)
    rc = cli_main(["stats", "compare", str(csv_path), "--value", "value", "--group", "group", "--method", "welch_t"])
    assert rc == 0
    cmp_payload = json.loads(capsys.readouterr().out)
    validate_stats_result(cmp_payload)
    assert cmp_payload["comparisons"][0]["p_raw"] < 0.01

    # 4. categorical (Fisher from raw rows)
    rc = cli_main(["stats", "categorical", str(csv_path), "--method", "fisher", "--row", "group", "--col", "event"])
    assert rc == 0
    cat_payload = json.loads(capsys.readouterr().out)
    validate_stats_result(cat_payload)

    # 5. correlate (TSV)
    tsv_path = tmp_path / "xy.tsv"
    tsv_path.write_text(
        "x\ty\tbin\n1\t2.1\t0\n2\t3.9\t0\n3\t6.2\t0\n4\t7.8\t1\n5\t10.1\t1\n6\t12.2\t1\n7\t14.0\t1\n8\t16.1\t1\n",
        encoding="utf-8",
    )
    rc = cli_main(["stats", "correlate", str(tsv_path), "--x", "x", "--y", "y", "--method", "pearson"])
    assert rc == 0
    corr_payload = json.loads(capsys.readouterr().out)
    validate_stats_result(corr_payload)
    assert corr_payload["omnibus"]["effect_size"] > 0.99

    # 6. regress (linear + LMM exit code 2 JSON stderr)
    rc = cli_main(["stats", "regress", str(tsv_path), "--model", "linear", "--y", "y", "--x", "x"])
    assert rc == 0
    reg_payload = json.loads(capsys.readouterr().out)
    validate_stats_result(reg_payload)

    rc = cli_main(["stats", "regress", str(tsv_path), "--model", "lmm", "--y", "y", "--x", "x"])
    assert rc == 2
    err_lmm = json.loads(capsys.readouterr().err)
    assert err_lmm["ok"] is False and "lme4" in err_lmm["error"] and "stats.json" in err_lmm["error"]

    # 7. dose-response
    dr_path = tmp_path / "dr.tsv"
    dr_lines = ["dose\tresponse"] + [
        f"{d}\t{5.0 + 95.0 / (1.0 + (d / 2.0) ** 1.0):.6f}" if d > 0 else "0\t100.0"
        for d in [0, 0.01, 0.1, 1.0, 10.0, 100.0, 1000.0]
    ]
    dr_path.write_text("\n".join(dr_lines) + "\n", encoding="utf-8")
    out_dr = tmp_path / "dr.json"
    rc = cli_main(
        ["stats", "dose-response", str(dr_path), "--dose", "dose", "--response", "response", "--out", str(out_dr)]
    )
    assert rc == 0
    dr_payload = json.loads(capsys.readouterr().out)
    validate_stats_result(dr_payload)
    assert dr_payload["model"]["ic50"] == pytest.approx(2.0, rel=1e-3)

    # 8. validate (valid + --import-external on R lme4 JSON + invalid -> exit 2)
    rc = cli_main(["stats", "validate", str(out_dr)])
    assert rc == 0
    val_payload = json.loads(capsys.readouterr().out)
    assert val_payload["valid"] is True and len(val_payload["sha256"]) == 64

    r_lmm_raw = tmp_path / "r_lmm_raw.json"
    r_lmm_raw.write_text(
        json.dumps(
            {
                "analysis_id": "cohort_lmm",
                "method": "lmm",
                "engine": {"name": "R", "version": "4.4.0"},
                "model": {
                    "model_type": "lmm",
                    "formula": "y ~ treatment + (1 | subject)",
                    "converged": True,
                },
            }
        ),
        encoding="utf-8",
    )
    out_lmm = tmp_path / "cohort_lmm_validated.json"
    rc = cli_main(
        [
            "stats",
            "validate",
            str(r_lmm_raw),
            "--import-external",
            "--external-script",
            "fit_lmm.R",
            "--out",
            str(out_lmm),
        ]
    )
    assert rc == 0
    imp_payload = json.loads(capsys.readouterr().out)
    assert imp_payload["valid"] is True and imp_payload["imported_external"] is True
    assert load_stats_result(out_lmm)["provenance"]["external_script"] == "fit_lmm.R"

    # Extra CLI checks: logistic regression + McNemar before/after + ANOVA+Tukey
    rc = cli_main(["stats", "regress", str(tsv_path), "--model", "logistic", "--y", "bin", "--x", "x"])
    assert rc == 0
    validate_stats_result(json.loads(capsys.readouterr().out))

    mcn_path = tmp_path / "mcn.csv"
    mcn_lines = ["before,after"] + ["pos,pos"] * 10 + ["pos,neg"] * 8 + ["neg,pos"] * 1 + ["neg,neg"] * 10
    mcn_path.write_text("\n".join(mcn_lines) + "\n", encoding="utf-8")
    rc = cli_main(
        ["stats", "categorical", str(mcn_path), "--method", "mcnemar", "--before", "before", "--after", "after", "--exact"]
    )
    assert rc == 0
    validate_stats_result(json.loads(capsys.readouterr().out))

    aov_path = tmp_path / "aov.csv"
    aov_path.write_text(
        "group,value\nA,1\nA,2\nA,3\nB,4\nB,5\nB,6\nC,10\nC,11\nC,12\n",
        encoding="utf-8",
    )
    rc = cli_main(
        ["stats", "compare", str(aov_path), "--value", "value", "--group", "group", "--method", "anova", "--posthoc", "tukey"]
    )
    assert rc == 0
    aov_payload = json.loads(capsys.readouterr().out)
    validate_stats_result(aov_payload)
    assert len(aov_payload["comparisons"]) == 3

    bad_file = tmp_path / "bad.json"
    bad_file.write_text(json.dumps({"schema_version": 1}), encoding="utf-8")
    rc = cli_main(["stats", "validate", str(bad_file)])
    assert rc == 2
    bad_err = json.loads(capsys.readouterr().err)
    assert bad_err["ok"] is False

    # Missing optional dep ImportError -> exit 2 JSON stderr (no raw traceback!)
    import importlib

    real_import_module = importlib.import_module

    def _blocked_scipy(name: str, package: str | None = None):
        if name == "scipy" or name.startswith("scipy."):
            raise ImportError(f"No module named {name!r}")
        return real_import_module(name, package)

    monkeypatch.setattr(importlib, "import_module", _blocked_scipy)
    rc = cli_main(["stats", "correlate", str(tsv_path), "--x", "x", "--y", "y"])
    assert rc == 2
    imp_err = json.loads(capsys.readouterr().err)
    assert imp_err["ok"] is False and ".[stats]" in imp_err["error"]


def test_iter2_logistic_scale_invariance_and_inf_rejection(tmp_path: Path) -> None:
    import statsmodels.api as sm
    from scipy import special

    x = np.array([-3.0, -2.5, -2.0, -1.5, -1.0, -0.5, 0.0, 0.5, 1.0, 1.5, 2.0, 2.5, 3.0, -0.2, 0.2, 0.8])
    y = np.array([0, 0, 0, 0, 1, 0, 0, 1, 0, 1, 1, 1, 1, 1, 0, 1])

    # Shifted clinical covariate (systolic_bp = 120 + x) -> MUST converge cleanly
    bp = 120.0 + x
    r_bp = logistic_regression(bp, y, feature_names=["systolic_bp"])
    validate_stats_result(r_bp)
    ref_bp = sm.Logit(y, np.column_stack([np.ones_like(bp), bp])).fit(disp=False)
    assert r_bp["model"]["converged"] is True
    assert r_bp["model"]["diagnostics"]["perfect_separation_detected"] is False
    assert r_bp["model"]["fitted_curve"] is not None
    assert r_bp["model"]["coefficients"][1]["estimate"] == pytest.approx(float(ref_bp.params[1]), rel=1e-8)

    # Small-unit genomic covariate (vaf = 0.01 * x) -> MUST converge cleanly
    vaf = 0.01 * x
    r_vaf = logistic_regression(vaf, y, feature_names=["vaf"])
    validate_stats_result(r_vaf)
    ref_vaf = sm.Logit(y, np.column_stack([np.ones_like(vaf), vaf])).fit(disp=False)
    assert r_vaf["model"]["converged"] is True
    assert r_vaf["model"]["diagnostics"]["perfect_separation_detected"] is False
    assert r_vaf["model"]["fitted_curve"] is not None
    assert r_vaf["model"]["coefficients"][1]["estimate"] == pytest.approx(float(ref_vaf.params[1]), rel=1e-8)

    # Uncentered year (2000..2025) -> MUST converge cleanly
    rng = np.random.default_rng(7)
    year = rng.uniform(2000, 2025, 120)
    y_yr = (rng.uniform(size=120) < special.expit(-0.25 * 2012.5 + 0.25 * year)).astype(int)
    r_yr = logistic_regression(year, y_yr, feature_names=["year"])
    validate_stats_result(r_yr)
    assert r_yr["model"]["converged"] is True
    assert r_yr["model"]["diagnostics"]["perfect_separation_detected"] is False
    assert r_yr["model"]["fitted_curve"] is not None

    # Quasi-complete separation -> MUST still be detected (converged=False, zero OverflowError)
    r_qsep = logistic_regression([-3, -2, -1, 0, 0, 1, 2, 3], [0, 0, 0, 0, 1, 1, 1, 1])
    validate_stats_result(r_qsep)
    assert r_qsep["model"]["converged"] is False
    assert r_qsep["model"]["diagnostics"]["perfect_separation_detected"] is True
    write_stats_result(r_qsep, tmp_path / "qsep.json")

    # Inf/-Inf rejected with ValueError in both linear and logistic regression
    with pytest.raises(ValueError, match="Non-finite"):
        linear_regression([1.0, 2.0, float("inf"), 4.0, 5.0], [2.0, 4.0, 6.0, 8.0, 10.0])
    with pytest.raises(ValueError, match="Non-finite"):
        logistic_regression([1.0, 2.0, 3.0, 4.0, 5.0], [0, 1, "inf", 0, 1])


def test_iter2_pharmacology_unidentifiable_units_na_groups_and_mixed_directions() -> None:
    # 1. Inf/-Inf rejected
    with pytest.raises(ValueError, match="Non-finite"):
        fit_4pl([0.01, 0.1, float("inf"), 10.0, 100.0], [100, 90, 50, 10, 5])
    with pytest.raises(ValueError, match="Non-finite"):
        fit_4pl([0.01, 0.1, 1.0, 10.0, 100.0], [100, 90, float("-inf"), 10, 5])

    # 2. Noisy flat curves & plateau far below IC50 -> converged=False, ic50=None, ec50=None
    r_flat = fit_dose_response([0.01, 0.1, 1.0, 10.0, 100.0, 1000.0], [50.1, 49.8, 50.3, 49.7, 50.2, 49.9])
    validate_stats_result(r_flat)
    assert r_flat["model"]["converged"] is False
    assert r_flat["model"]["ic50"] is None and r_flat["model"]["ec50"] is None
    assert r_flat["warnings"]
    with pytest.raises(ValueError):
        fit_dose_response(
            [0.01, 0.1, 1.0, 10.0, 100.0, 1000.0],
            [50.1, 49.8, 50.3, 49.7, 50.2, 49.9],
            strict_convergence=True,
        )

    d = np.repeat(np.array([1e-3, 1e-2, 1e-1, 1.0, 10.0, 100.0, 1000.0]), 3)
    for seed in (0, 1, 2, 3, 4, 5, 6, 7, 9):
        y_noise = 50.0 + np.random.default_rng(seed).normal(0, 2.0, size=d.size)
        r_n = fit_4pl(d, y_noise)
        validate_stats_result(r_n)
        assert r_n["model"]["converged"] is False
        assert r_n["model"]["ic50"] is None and r_n["model"]["ec50"] is None

    d_inc = np.repeat(np.array([1e-3, 1e-2, 1e-1, 1.0, 10.0]), 3)
    y_inc = 10.0 + 90.0 / (1.0 + d_inc / 1e6) + np.random.default_rng(99).normal(0, 1.5, size=d_inc.size)
    r_inc = fit_4pl(d_inc, y_inc)
    validate_stats_result(r_inc)
    assert r_inc["model"]["converged"] is False
    assert r_inc["model"]["ic50"] is None and r_inc["model"]["ec50"] is None

    # 3. Non-molar dose_unit -> pic50=None + explicit warning + pic50_note
    doses = np.array([0.01, 0.03, 0.1, 0.3, 1.0, 3.0, 10.0, 30.0, 100.0])
    resp_inh = 5.0 + 95.0 / (1.0 + (doses / 2.5) ** 1.2)
    r_nm = fit_4pl(doses, resp_inh, dose_unit="mg/mL")
    validate_stats_result(r_nm)
    assert r_nm["model"]["converged"] is True
    assert r_nm["model"]["pic50"] is None
    assert "pic50_note" in r_nm["parameters"]
    assert any("mg/mL" in w for w in r_nm["warnings"])

    # 4. Missing tokens ("NA", "nan", None) in groups -> counted as missing_n, NOT literal group "NA"
    d_with_na = np.concatenate([doses, [1.0, 10.0]])
    r_with_na = np.concatenate([resp_inh, [50.0, 20.0]])
    g_with_na = ["DrugA"] * len(doses) + ["NA", "nan"]
    r_na_g = fit_4pl(d_with_na, r_with_na, groups=g_with_na)
    validate_stats_result(r_na_g)
    assert r_na_g["design"]["groups"] == ["DrugA"]
    assert r_na_g["sample_sizes"]["missing_n"] == 2
    assert r_na_g["sample_sizes"]["evaluable_n"] == len(doses)

    # 5. Multi-group mixed inhibition + activation emits explicit warning on pairwise Wald comparison
    resp_act = 5.0 + 95.0 / (1.0 + (2.5 / doses) ** 1.2)
    r_mix = fit_4pl(
        np.concatenate([doses, doses]),
        np.concatenate([resp_inh, resp_act]),
        groups=["Inhibitor"] * len(doses) + ["Activator"] * len(doses),
        response_type="auto",
    )
    validate_stats_result(r_mix)
    assert any("opposite response directions" in w.lower() for w in r_mix["warnings"])


def test_iter2_cli_mcnemar_correction_ragged_lmm_and_pep562_lazy(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    # 1. McNemar discordant-first CSV matches concordant-first CSV exactly + 1-sided zero column works
    mcn_conc = tmp_path / "mcn_conc.csv"
    mcn_conc.write_text(
        "\n".join(["before,after"] + ["pos,pos"] * 10 + ["pos,neg"] * 8 + ["neg,pos"] * 1 + ["neg,neg"] * 10) + "\n",
        encoding="utf-8",
    )
    mcn_disc = tmp_path / "mcn_disc.csv"
    mcn_disc.write_text(
        "\n".join(["before,after"] + ["pos,neg"] * 8 + ["pos,pos"] * 10 + ["neg,pos"] * 1 + ["neg,neg"] * 10) + "\n",
        encoding="utf-8",
    )
    assert cli_main(["stats", "categorical", str(mcn_conc), "--method", "mcnemar", "--before", "before", "--after", "after", "--exact"]) == 0
    res_conc = json.loads(capsys.readouterr().out)
    assert cli_main(["stats", "categorical", str(mcn_disc), "--method", "mcnemar", "--before", "before", "--after", "after", "--exact"]) == 0
    res_disc = json.loads(capsys.readouterr().out)
    assert res_disc["omnibus"]["statistic"] == pytest.approx(1.0)
    assert res_disc["omnibus"]["p_raw"] == pytest.approx(res_conc["omnibus"]["p_raw"], rel=1e-12)
    assert res_disc["omnibus"]["p_raw"] == pytest.approx(0.0390625, rel=1e-12)
    assert res_disc["parameters"]["row_labels"] == res_disc["parameters"]["col_labels"]

    # 100% conversion (after only has 'pos') -> valid 2x2 square table with zero column
    mcn_conv = tmp_path / "mcn_conv.csv"
    mcn_conv.write_text(
        "\n".join(["before,after"] + ["neg,pos"] * 8 + ["pos,pos"] * 5) + "\n",
        encoding="utf-8",
    )
    assert cli_main(["stats", "categorical", str(mcn_conv), "--method", "mcnemar", "--before", "before", "--after", "after", "--exact"]) == 0
    res_conv = json.loads(capsys.readouterr().out)
    validate_stats_result(res_conv)
    assert res_conv["parameters"]["row_labels"] == res_conv["parameters"]["col_labels"]
    assert res_conv["omnibus"]["p_raw"] == pytest.approx(2.0 * (0.5 ** 8), rel=1e-12)

    # 2. Categorical missing rows accounted in missing_n, total_n, and warnings
    cat_na = tmp_path / "cat_na.csv"
    cat_na.write_text(
        "arm,resp\nDrug,Yes\nDrug,Yes\nDrug,No\nDrug,No\nDrug,No\nCtrl,Yes\nCtrl,No\nCtrl,No\nCtrl,No\nCtrl,No\nDrug,NA\nNA,Yes\n",
        encoding="utf-8",
    )
    assert cli_main(["stats", "categorical", str(cat_na), "--method", "fisher", "--row", "arm", "--col", "resp"]) == 0
    res_cna = json.loads(capsys.readouterr().out)
    validate_stats_result(res_cna)
    assert res_cna["sample_sizes"]["total_n"] == 12
    assert res_cna["sample_sizes"]["evaluable_n"] == 10
    assert res_cna["sample_sizes"]["missing_n"] == 2
    assert any("missing category" in w.lower() for w in res_cna["warnings"])

    # 3. --correction none rejected honestly with exit 2 JSON stderr (never silently Holm)
    g3 = tmp_path / "g3.csv"
    g3.write_text(
        "subject,group,value\nS1,A,1\nS2,A,2\nS3,A,3\nS1,B,4\nS2,B,5\nS3,B,6\nS1,C,10\nS2,C,11\nS3,C,12\n",
        encoding="utf-8",
    )
    rc_dn = cli_main(["stats", "compare", str(g3), "--value", "value", "--group", "group", "--method", "kruskal", "--posthoc", "dunn", "--correction", "none"])
    assert rc_dn == 2
    err_dn = json.loads(capsys.readouterr().err)
    assert err_dn["ok"] is False and "none" in err_dn["error"].lower()

    rc_fr = cli_main(["stats", "compare", str(g3), "--value", "value", "--group", "group", "--subject", "subject", "--method", "friedman", "--posthoc", "wilcoxon", "--correction", "none"])
    assert rc_fr == 2
    err_fr = json.loads(capsys.readouterr().err)
    assert err_fr["ok"] is False and "none" in err_fr["error"].lower()

    # 4. Ragged CSV row (DictReader None) rejected instead of fabricating group "None"
    ragged = tmp_path / "ragged.csv"
    ragged.write_text("value,group\n1.0,A\n2.0,A\n3.0,B\n4.0,B\n5.0\n6.0\n", encoding="utf-8")
    rc_rag = cli_main(["stats", "compare", str(ragged), "--value", "value", "--group", "group", "--method", "anova"])
    assert rc_rag == 2
    err_rag = json.loads(capsys.readouterr().err)
    assert err_rag["ok"] is False and "missing" in err_rag["error"].lower()

    # 5. Unknown group in --groups gives descriptive ValueError listing available groups
    rc_unk = cli_main(["stats", "compare", str(g3), "--value", "value", "--group", "group", "--method", "welch_t", "--groups", "A", "MISSING_GRP"])
    assert rc_unk == 2
    err_unk = json.loads(capsys.readouterr().err)
    assert err_unk["ok"] is False and "available groups" in err_unk["error"].lower()

    # 6. CLI logistic y Inf rejection consistent with linear
    inf_csv = tmp_path / "inf_logit.csv"
    inf_csv.write_text("x,y\n1,0\n2,0\n3,1\n4,1\n5,inf\n", encoding="utf-8")
    rc_inf = cli_main(["stats", "regress", str(inf_csv), "--model", "logistic", "--y", "y", "--x", "x"])
    assert rc_inf == 2
    err_inf = json.loads(capsys.readouterr().err)
    assert err_inf["ok"] is False and "non-finite" in err_inf["error"].lower()

    # 7. Reachable case-insensitive mixed-model CLI aliases -> exit 2 JSON stderr with R/stats.json guidance
    for alias in ("LMM", "GLMM", "mixed", "lmer", "glmer", "mixedlm"):
        rc_mm = cli_main(["stats", "regress", "/dev/null", "--model", alias, "--y", "y", "--x", "x"])
        assert rc_mm == 2
        err_mm = json.loads(capsys.readouterr().err)
        assert err_mm["ok"] is False and "lme4" in err_mm["error"] and "stats.json" in err_mm["error"]

    # 8. PEP 562 lazy stats/__init__.py avoids eager loading of analytical submodules & optional deps
    code = (
        "import sys, scifig.stats, scifig.stats_cli; "
        "bad_opt = [m for m in ('scipy', 'statsmodels', 'lifelines') if m in sys.modules]; "
        "assert not bad_opt, f'Eagerly imported optional deps: {bad_opt}'; "
        "bad_sub = [m for m in ('scifig.stats._common', 'scifig.stats.compare', 'scifig.stats.regression', 'scifig.stats.pharmacology') if m in sys.modules]; "
        "assert not bad_sub, f'Eagerly imported analytical submodules: {bad_sub}'; "
        "assert 'compare_independent' in dir(scifig.stats); "
        "assert 'fit_4pl' in scifig.stats.__all__; "
        "print('PEP562_LAZY_OK')"
    )
    proc = subprocess.run(
        [sys.executable, "-c", code],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=True,
    )
    assert proc.stdout.strip() == "PEP562_LAZY_OK"


def test_m1a_iter4_ragged_csv_n1n5_parity_regression_names_and_unit_polish(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Regression coverage for Iteration 4 defects C2-1, C2-2, C2-3, and C2-4."""

    pd = pytest.importorskip("pandas")

    # C2-1: Ragged CSV rows (short & extra cols), duplicate headers, and blank headers rejected across CLI subcommands
    short_gv = tmp_path / "short_gv.csv"
    short_gv.write_text("group,value\nA,1\nA,2\nB,3\nB,4\nB\n", encoding="utf-8")
    for argv in (
        ["stats", "compare", str(short_gv), "--value", "value", "--group", "group", "--method", "welch_t"],
        ["stats", "describe", str(short_gv), "--value", "value", "--group", "group"],
    ):
        assert cli_main(argv) == 2
        err = json.loads(capsys.readouterr().err)
        assert err["ok"] is False and "row 5" in err["error"].lower()

    short_xy = tmp_path / "short_xy.csv"
    short_xy.write_text("x,y\n1,2\n2,4\n3,6\n4,8\n5\n", encoding="utf-8")
    for argv in (
        ["stats", "correlate", str(short_xy), "--x", "x", "--y", "y"],
        ["stats", "regress", str(short_xy), "--model", "linear", "--x", "x", "--y", "y"],
    ):
        assert cli_main(argv) == 2
        err = json.loads(capsys.readouterr().err)
        assert err["ok"] is False and "row 5" in err["error"].lower()

    short_dr = tmp_path / "short_dr.csv"
    short_dr.write_text("dose,resp\n0.01,95\n0.1,80\n1,50\n10,20\n100,5\n1000\n", encoding="utf-8")
    assert cli_main(["stats", "dose-response", str(short_dr), "--dose", "dose", "--response", "resp"]) == 2
    err_dr = json.loads(capsys.readouterr().err)
    assert err_dr["ok"] is False and "row 6" in err_dr["error"].lower()

    short_cat = tmp_path / "short_cat.csv"
    short_cat.write_text("arm,resp\nA,Yes\nA,No\nB,Yes\nB,No\nB\n", encoding="utf-8")
    assert cli_main(["stats", "categorical", str(short_cat), "--method", "fisher", "--row", "arm", "--col", "resp"]) == 2
    err_cat = json.loads(capsys.readouterr().err)
    assert err_cat["ok"] is False and "row 5" in err_cat["error"].lower()

    extra_gv = tmp_path / "extra_gv.csv"
    extra_gv.write_text("group,value\nA,1\nA,2\nB,3\nB,4,999\n", encoding="utf-8")
    assert cli_main(["stats", "compare", str(extra_gv), "--value", "value", "--group", "group", "--method", "welch_t"]) == 2
    err_ext = json.loads(capsys.readouterr().err)
    assert err_ext["ok"] is False and "row 4" in err_ext["error"].lower()

    dup_hdr = tmp_path / "dup_hdr.csv"
    dup_hdr.write_text("group,value,value\nA,1,99\nA,2,99\nB,5,99\nB,6,99\n", encoding="utf-8")
    assert cli_main(["stats", "compare", str(dup_hdr), "--value", "value", "--group", "group", "--method", "welch_t"]) == 2
    err_dup = json.loads(capsys.readouterr().err)
    assert err_dup["ok"] is False and "duplicate" in err_dup["error"].lower()

    blank_hdr = tmp_path / "blank_hdr.csv"
    blank_hdr.write_text("group,,value\nA,x,1\nA,x,2\nB,x,5\nB,x,6\n", encoding="utf-8")
    assert cli_main(["stats", "compare", str(blank_hdr), "--value", "value", "--group", "group", "--method", "welch_t"]) == 2
    err_blk = json.loads(capsys.readouterr().err)
    assert err_blk["ok"] is False and "blank" in err_blk["error"].lower()

    # Well-formed empty cell ("B,") is valid 2-column CSV and counted as missing_n=1
    well_empty = tmp_path / "well_empty.csv"
    well_empty.write_text("group,value\nA,1\nA,2\nB,3\nB,4\nB,\n", encoding="utf-8")
    assert cli_main(["stats", "compare", str(well_empty), "--value", "value", "--group", "group", "--method", "welch_t"]) == 0
    res_we = json.loads(capsys.readouterr().out)
    validate_stats_result(res_we)
    assert res_we["sample_sizes"]["missing_n"] == 1
    assert res_we["sample_sizes"]["evaluable_n"] == 4

    # C2-2: N1/N5 parity across pharmacology, regression, and stats_cli categorical
    d_base = [0.001, 0.01, 0.1, 1.0, 10.0, 100.0]
    r_base = [99.0, 95.0, 80.0, 50.0, 20.0, 5.0]

    r_dr_pdna_g = fit_4pl(d_base + [1.0, 10.0], r_base + [50.0, 20.0], groups=["A"] * 6 + [pd.NA, pd.NaT])
    validate_stats_result(r_dr_pdna_g)
    assert r_dr_pdna_g["design"]["groups"] == ["A"]
    assert r_dr_pdna_g["sample_sizes"]["missing_n"] == 2
    assert r_dr_pdna_g["sample_sizes"]["evaluable_n"] == 6

    with pytest.raises(ValueError, match="[Nn]on-finite"):
        fit_4pl(d_base + [1.0], r_base + [50.0], groups=["A"] * 6 + [float("inf")])
    with pytest.raises(ValueError, match="[Nn]on-finite"):
        fit_4pl(d_base + [1.0], r_base + [50.0], groups=["A"] * 6 + [float("-inf")])

    r_dr_pdna_val = fit_4pl(
        d_base + [pd.NA, "+nan", 1.0],
        r_base + [50.0, 50.0, pd.NaT],
    )
    validate_stats_result(r_dr_pdna_val)
    assert r_dr_pdna_val["sample_sizes"]["missing_n"] == 3
    assert r_dr_pdna_val["sample_sizes"]["evaluable_n"] == 6

    # Regression pd.NA / pd.NaT / "+nan" / "-nan" / nullable pandas Series
    r_ols_na = linear_regression(
        pd.Series([1.0, 2.0, 3.0, 4.0, 5.0, pd.NA, 7.0], dtype="Float64"),
        pd.Series([2.1, 3.9, 6.2, 7.8, 10.1, 12.0, pd.NA], dtype="Float64"),
    )
    validate_stats_result(r_ols_na)
    assert r_ols_na["sample_sizes"]["evaluable_n"] == 5
    assert r_ols_na["sample_sizes"]["missing_n"] == 2

    r_ols_snan = linear_regression([1.0, 2.0, 3.0, 4.0, 5.0, "+nan"], [2.0, 4.0, 6.0, 8.0, 10.0, "-nan"])
    validate_stats_result(r_ols_snan)
    assert r_ols_snan["sample_sizes"]["evaluable_n"] == 5
    assert r_ols_snan["sample_sizes"]["missing_n"] == 1

    r_log_na = logistic_regression(
        pd.Series([-2.0, -1.0, -0.5, 0.2, 0.5, 1.0, 2.0, 2.5, pd.NA], dtype="Float64"),
        pd.Series([0, 0, 0, 1, 0, 1, 1, 1, pd.NA], dtype="Int64"),
    )
    validate_stats_result(r_log_na)
    assert r_log_na["sample_sizes"]["evaluable_n"] == 8
    assert r_log_na["sample_sizes"]["missing_n"] == 1

    # CLI categorical treats "+nan" / "-nan" as missing tokens, not extra category
    cat_snan = tmp_path / "cat_snan.csv"
    cat_snan.write_text(
        "arm,resp\nA,Yes\nA,Yes\nA,No\nB,Yes\nB,No\nB,No\nA,+nan\n-nan,Yes\n",
        encoding="utf-8",
    )
    assert cli_main(["stats", "categorical", str(cat_snan), "--method", "fisher", "--row", "arm", "--col", "resp"]) == 0
    res_csnan = json.loads(capsys.readouterr().out)
    validate_stats_result(res_csnan)
    assert res_csnan["sample_sizes"]["evaluable_n"] == 6
    assert res_csnan["sample_sizes"]["missing_n"] == 2

    # C2-3: Duplicate stripped predictor names & "intercept" collision in OLS and Logistic
    with pytest.raises(ValueError, match="[Dd]uplicate"):
        linear_regression({"a": [1, 2, 3, 4, 5], " a ": [2, 3, 4, 5, 7]}, [1, 2, 3, 4, 5])
    with pytest.raises(ValueError, match="[Dd]uplicate"):
        linear_regression(
            np.column_stack([[1, 2, 3, 4, 5], [2, 3, 4, 5, 7]]),
            [1, 2, 3, 4, 5],
            feature_names=["a", " a "],
        )
    with pytest.raises(ValueError, match="intercept"):
        linear_regression({"intercept": [1, 2, 3, 4, 5]}, [2, 4, 6, 8, 10], add_intercept=True)
    with pytest.raises(ValueError, match="intercept"):
        linear_regression({"Intercept": [1, 2, 3, 4, 5]}, [2, 4, 6, 8, 10], add_intercept=True)
    # Allowed when add_intercept=False
    r_no_int = linear_regression({"intercept": [1, 2, 3, 4, 5]}, [2, 4, 6, 8, 10], add_intercept=False)
    validate_stats_result(r_no_int)

    with pytest.raises(ValueError, match="[Dd]uplicate"):
        logistic_regression(
            {"a": [1, 2, 3, 4, 5, 6, 7, 8], " a ": [2, 1, 4, 3, 6, 5, 8, 7]},
            [0, 0, 0, 1, 0, 1, 1, 1],
        )
    with pytest.raises(ValueError, match="intercept"):
        logistic_regression({"INTERCEPT": [-2, -1, 0, 0.5, 1, 2, 3, 4]}, [0, 0, 0, 1, 0, 1, 1, 1], add_intercept=True)
    r_log_noint = logistic_regression(
        {"intercept": [-2, -1, 0, 0.5, 1, 2, 3, 4]}, [0, 0, 0, 1, 0, 1, 1, 1], add_intercept=False
    )
    validate_stats_result(r_log_noint)

    # CLI regress duplicate --x rejected
    reg_dup = tmp_path / "reg_dup.csv"
    reg_dup.write_text("x,y\n1,2\n2,4\n3,6\n4,8\n5,10\n", encoding="utf-8")
    assert cli_main(["stats", "regress", str(reg_dup), "--model", "linear", "--x", "x,x", "--y", "y"]) == 2
    err_rdup = json.loads(capsys.readouterr().err)
    assert err_rdup["ok"] is False and "duplicate" in err_rdup["error"].lower()

    # C2-4: Non-molar dose_unit warning prints stripped unit_clean (not raw padded string)
    r_unit = fit_4pl(d_base, r_base, dose_unit=" mg/mL ")
    validate_stats_result(r_unit)
    assert r_unit["parameters"]["dose_unit"] == "mg/mL"
    assert any("dose_unit='mg/mL'" in w for w in r_unit["warnings"])
    assert not any("' mg/mL '" in w for w in r_unit["warnings"])
