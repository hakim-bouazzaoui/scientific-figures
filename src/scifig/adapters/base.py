"""Shared planning and execution primitives for specialized render adapters."""

from __future__ import annotations

import functools
import importlib.util
import json
import os
import shlex
import shutil
import subprocess
from pathlib import Path
from typing import Any, Iterable


def adapter_plan(
    *,
    renderer_id: str,
    figure_type: str,
    output_path: str | Path,
    command: list[str] | None,
    generated_files: Iterable[str | Path] = (),
    dependencies: Iterable[dict[str, str]] = (),
    notes: Iterable[str] = (),
    analysis: dict[str, Any] | None = None,
) -> dict[str, Any]:
    return {
        "schema_version": 1,
        "renderer_id": renderer_id,
        "figure_type": figure_type,
        "output_path": str(output_path),
        "command": list(command) if command else None,
        "command_shell": shlex.join(command) if command else None,
        "generated_files": [str(Path(path)) for path in generated_files],
        "dependencies": list(dependencies),
        "notes": list(notes),
        "analysis": analysis or {},
        "executed": False,
    }


def write_adapter_plan(plan: dict[str, Any], path: str | Path) -> Path:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(plan, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return target


@functools.lru_cache(maxsize=4)
def _cached_r_runtime(rscript_path: str, r_libs_user: str, r_libs: str) -> Any:
    del r_libs_user, r_libs
    from ..r import runtime as r_runtime

    return r_runtime.detect_r_runtime(rscript=rscript_path)


def dependency_findings(plan: dict[str, Any]) -> list[dict[str, str]]:
    findings: list[dict[str, str]] = []
    deps = list(plan.get("dependencies", []))
    needs_r_check = any(dep.get("kind") == "r-package" and dep.get("name") for dep in deps)

    r_info: Any = None
    if needs_r_check:
        rscript_path = shutil.which("Rscript")
        if rscript_path is not None:
            try:
                r_info = _cached_r_runtime(
                    rscript_path,
                    os.environ.get("R_LIBS_USER", ""),
                    os.environ.get("R_LIBS", ""),
                )
            except Exception:  # noqa: BLE001
                r_info = None

    for dep in deps:
        kind = dep.get("kind")
        name = dep.get("name")
        if not name:
            continue
        if kind == "executable" and shutil.which(name) is None:
            findings.append({"severity": "warning", "dependency": name, "message": f"executable {name!r} is not available"})
        elif kind == "python-module" and importlib.util.find_spec(name) is None:
            findings.append({"severity": "warning", "dependency": name, "message": f"Python module {name!r} is not available"})
        elif kind == "r-package":
            if r_info is not None and getattr(r_info, "available", False):
                if not r_info.has_package(name):
                    findings.append(
                        {
                            "severity": "warning",
                            "dependency": name,
                            "message": (
                                f"R package {name!r} is not installed; run "
                                f"`scifig r install-plan --packages {name}` for a read-only install script"
                            ),
                        }
                    )
            else:
                findings.append(
                    {
                        "severity": "info",
                        "dependency": name,
                        "message": f"R package {name!r} will be checked by the generated R script at execution",
                    }
                )
    return findings


def _blocking_missing_dependencies(plan: dict[str, Any]) -> list[str]:
    missing: list[str] = []
    for dep in plan.get("dependencies", []):
        kind = dep.get("kind")
        name = dep.get("name")
        if not name:
            continue
        if kind == "executable" and shutil.which(name) is None:
            missing.append(f"executable:{name}")
        elif kind == "python-module" and importlib.util.find_spec(name) is None:
            missing.append(f"python-module:{name}")
    return missing


def execute_adapter_plan(
    plan: dict[str, Any],
    *,
    cwd: str | Path | None = None,
    timeout: int | None = None,
) -> dict[str, Any]:
    """Execute only an explicitly requested adapter plan.

    Planning never installs dependencies. Execution also never installs them: a
    missing executable/module is reported as an error and must be resolved by
    the user/environment explicitly.
    """

    command = plan.get("command")
    if not command:
        raise RuntimeError(f"renderer {plan.get('renderer_id')!r} is plan/handoff-only and has no local command")
    missing = _blocking_missing_dependencies(plan)
    if missing:
        raise RuntimeError("missing adapter dependencies: " + ", ".join(missing))
    completed = subprocess.run(
        list(command),
        cwd=str(cwd) if cwd else None,
        check=False,
        capture_output=True,
        text=True,
        timeout=timeout,
    )
    result = dict(plan)
    result["executed"] = True
    result["returncode"] = completed.returncode
    result["stdout"] = completed.stdout
    result["stderr"] = completed.stderr
    if completed.returncode != 0:
        raise RuntimeError(
            f"adapter command failed with exit code {completed.returncode}:\n{completed.stderr.strip()}"
        )
    return result
