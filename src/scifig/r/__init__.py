"""External Rscript ecosystem runtime, package catalog, theme bridge, and CLI.

Strictly clean-room: zero ``rpy2`` imports and zero silent package installation.
"""

from __future__ import annotations

from .bridge import capture_r_environment, materialize_r_theme, write_r_context
from .cli import dispatch_r, register_r_subparser
from .packages import (
    generate_install_plan,
    get_package,
    list_packages,
    list_tiers,
    load_r_registry,
)
from .runner import RRunResult, RScriptExecutionError, run_r_script
from .runtime import RRuntimeInfo, detect_r_runtime

__all__ = [
    "RRunResult",
    "RRuntimeInfo",
    "RScriptExecutionError",
    "capture_r_environment",
    "detect_r_runtime",
    "dispatch_r",
    "generate_install_plan",
    "get_package",
    "list_packages",
    "list_tiers",
    "load_r_registry",
    "materialize_r_theme",
    "register_r_subparser",
    "run_r_script",
    "write_r_context",
]
