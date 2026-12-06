"""Shared pytest capability-marker hooks for unit and integration tests."""

from __future__ import annotations

import functools
import importlib.util
import shutil
import subprocess

import pytest


@functools.lru_cache(maxsize=1)
def _installed_r_packages() -> frozenset[str]:
    if shutil.which("Rscript") is None:
        return frozenset()
    proc = subprocess.run(
        ["Rscript", "--no-site-file", "--no-init-file", "-e", "cat(rownames(installed.packages()), sep='\\n')"],
        capture_output=True,
        text=True,
        check=False,
        timeout=20,
    )
    if proc.returncode != 0:
        return frozenset()
    return frozenset(line.strip() for line in proc.stdout.splitlines() if line.strip())


def pytest_runtest_setup(item: pytest.Item) -> None:
    """Auto-skip tests explicitly tagged with optional external capability markers when absent."""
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
        required_pkgs = [str(arg) for arg in r_marker.args]
        if required_pkgs:
            installed = _installed_r_packages()
            missing = [pkg for pkg in required_pkgs if pkg not in installed]
            if missing:
                pytest.skip(f"Required R package(s) not installed: {', '.join(missing)}")

    if item.get_closest_marker("requires_nf_metro") is not None:
        if shutil.which("nf-metro") is None:
            pytest.skip("Optional external tool 'nf-metro' is not installed")

    if item.get_closest_marker("requires_svg_render") is not None:
        if importlib.util.find_spec("cairosvg") is None or importlib.util.find_spec("resvg_py") is None:
            pytest.skip("Optional SVG rendering backends (cairosvg, resvg_py) are not installed")
