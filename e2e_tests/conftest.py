"""Shared pytest configuration, isolation fixtures, and dataset fixtures for `e2e_tests/`."""

from __future__ import annotations

import copy
import importlib.util
import os
from pathlib import Path
from typing import Any, Iterator

import pytest

# Force headless Agg backend before any test imports pyplot
os.environ.setdefault("MPLBACKEND", "Agg")
try:
    import matplotlib

    matplotlib.use("Agg")
except ImportError:  # pragma: no cover - collection safety when system pytest runs outside .venv
    matplotlib = None  # type: ignore[assignment]

from e2e_tests.fixtures_data import (
    build_agreement_concordance_data,
    build_dose_response_data,
    build_enrichment_table,
    build_external_r_lmm_stats,
    build_genomics_de_tables,
    build_gwas_10k_data,
    build_oncology_rct_cohort,
    build_pca_matrix_data,
    build_sbs96_spectrum_data,
    build_superplot_data,
    build_vaf_coverage_data,
)


def pytest_configure(config: pytest.Config) -> None:
    """Register custom E2E tier and optional-capability markers."""
    config.addinivalue_line("markers", "e2e: opaque-box end-to-end verification tests")
    config.addinivalue_line("markers", "tier1: Tier 1 1-to-1 feature coverage tests (50 features)")
    config.addinivalue_line("markers", "tier2: Tier 2 boundary, corner, negative & statistical integrity tests")
    config.addinivalue_line("markers", "tier3: Tier 3 cross-feature pairwise combination tests")
    config.addinivalue_line("markers", "tier4: Tier 4 real-world biomedical, clinical & genomics workloads")
    config.addinivalue_line("markers", "requires_qc: test requires optional PyMuPDF & Pillow QC dependencies")
    config.addinivalue_line("markers", "requires_fignimble: test requires native fignimble installation")
    config.addinivalue_line("markers", "requires_r: test requires Rscript and optionally listed R packages")
    config.addinivalue_line("markers", "requires_nf_metro: test requires nf-metro CLI installation")
    config.addinivalue_line("markers", "requires_svg_render: test requires cairosvg and resvg_py backends")


def _r_installed_packages() -> frozenset[str]:
    import shutil
    import subprocess

    cache = getattr(_r_installed_packages, "_cache", None)
    if cache is not None:
        return cache
    if shutil.which("Rscript") is None:
        result: frozenset[str] = frozenset()
    else:
        proc = subprocess.run(
            ["Rscript", "--no-site-file", "--no-init-file", "-e", "cat(rownames(installed.packages()), sep='\\n')"],
            capture_output=True,
            text=True,
            check=False,
            timeout=20,
        )
        result = (
            frozenset(line.strip() for line in proc.stdout.splitlines() if line.strip())
            if proc.returncode == 0
            else frozenset()
        )
    setattr(_r_installed_packages, "_cache", result)
    return result


def pytest_runtest_setup(item: pytest.Item) -> None:
    """Auto-skip ONLY tests explicitly tagged with optional external tool markers when absent."""
    import shutil

    if item.get_closest_marker("requires_qc") is not None:
        if importlib.util.find_spec("pymupdf") is None or importlib.util.find_spec("PIL") is None:
            pytest.skip("Optional QC dependencies (pymupdf, Pillow) are not installed")
    if item.get_closest_marker("requires_fignimble") is not None:
        if importlib.util.find_spec("fignimble") is None:
            pytest.skip("Optional external tool 'fignimble' is not installed")
    r_marker = item.get_closest_marker("requires_r")
    if r_marker is not None:
        if shutil.which("Rscript") is None:
            pytest.skip("Optional external tool 'Rscript' is not installed")
        missing = [str(pkg) for pkg in r_marker.args if str(pkg) not in _r_installed_packages()]
        if missing:
            pytest.skip(f"Required R package(s) not installed: {', '.join(missing)}")
    if item.get_closest_marker("requires_nf_metro") is not None:
        if shutil.which("nf-metro") is None:
            pytest.skip("Optional external tool 'nf-metro' is not installed")
    if item.get_closest_marker("requires_svg_render") is not None:
        if importlib.util.find_spec("cairosvg") is None or importlib.util.find_spec("resvg_py") is None:
            pytest.skip("Optional SVG rendering backends (cairosvg, resvg_py) are not installed")


@pytest.fixture(autouse=True)
def _isolate_matplotlib_state() -> Iterator[None]:
    """Restore Matplotlib rcParams snapshot and close all figures after every test."""
    if matplotlib is None:
        yield
        return

    import matplotlib.pyplot as plt

    orig_rc = {
        key: copy.deepcopy(value) if isinstance(value, list) else value
        for key, value in matplotlib.rcParams.copy().items()
    }
    try:
        yield
    finally:
        plt.close("all")
        # Restore only writable rcParams keys (skip read-only/deprecated keys safely)
        for key, value in orig_rc.items():
            try:
                if matplotlib.rcParams.get(key) != value:
                    matplotlib.rcParams[key] = copy.deepcopy(value) if isinstance(value, list) else value
            except Exception:
                continue


@pytest.fixture(scope="session")
def repo_root() -> Path:
    """Return the absolute path to the repository root."""
    return Path(__file__).resolve().parents[1]


# ---------------------------------------------------------------------------
# Deterministic Fixed-Seed Dataset Fixtures (tmp_path-scoped)
# ---------------------------------------------------------------------------


@pytest.fixture()
def superplot_data(tmp_path: Path) -> dict[str, Any]:
    return build_superplot_data(tmp_path / "superplot_data")


@pytest.fixture()
def dose_response_data(tmp_path: Path) -> dict[str, Any]:
    return build_dose_response_data(tmp_path / "dose_response_data")


@pytest.fixture()
def oncology_rct_cohort(tmp_path: Path) -> dict[str, Any]:
    return build_oncology_rct_cohort(tmp_path / "oncology_rct_cohort")


@pytest.fixture()
def agreement_concordance_data(tmp_path: Path) -> dict[str, Any]:
    return build_agreement_concordance_data(tmp_path / "agreement_concordance_data")


@pytest.fixture()
def genomics_de_tables(tmp_path: Path) -> dict[str, Any]:
    return build_genomics_de_tables(tmp_path / "genomics_de_tables")


@pytest.fixture()
def gwas_10k_data(tmp_path: Path) -> dict[str, Any]:
    return build_gwas_10k_data(tmp_path / "gwas_10k_data")


@pytest.fixture()
def pca_matrix_data(tmp_path: Path) -> dict[str, Any]:
    return build_pca_matrix_data(tmp_path / "pca_matrix_data")


@pytest.fixture()
def sbs96_spectrum_data(tmp_path: Path) -> dict[str, Any]:
    return build_sbs96_spectrum_data(tmp_path / "sbs96_spectrum_data")


@pytest.fixture()
def enrichment_table(tmp_path: Path) -> dict[str, Any]:
    return build_enrichment_table(tmp_path / "enrichment_table")


@pytest.fixture()
def vaf_coverage_data(tmp_path: Path) -> dict[str, Any]:
    return build_vaf_coverage_data(tmp_path / "vaf_coverage_data")


@pytest.fixture()
def external_r_lmm_stats(tmp_path: Path) -> dict[str, Any]:
    return build_external_r_lmm_stats(tmp_path / "external_r_lmm_stats")
