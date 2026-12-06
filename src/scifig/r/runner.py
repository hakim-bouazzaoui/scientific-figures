"""Subprocess Rscript execution with scifig token/theme injection and Rplots.pdf guard."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from importlib.resources import files
from pathlib import Path

from ..resource_loader import resource_text
from ..tokens import resolve_sans_font


class RScriptExecutionError(RuntimeError):
    """Raised when an external Rscript execution fails or leaks stray Rplots.pdf."""

    def __init__(
        self,
        message: str,
        *,
        returncode: int | None = None,
        stdout: str = "",
        stderr: str = "",
        command: tuple[str, ...] = (),
        rplots_pdf_created: bool = False,
    ) -> None:
        super().__init__(message)
        self.returncode = returncode
        self.stdout = stdout
        self.stderr = stderr
        self.command = command
        self.rplots_pdf_created = rplots_pdf_created


@dataclass(frozen=True)
class RRunResult:
    """Structured result of an external ``Rscript`` execution."""

    ok: bool
    returncode: int
    command: tuple[str, ...]
    stdout: str
    stderr: str
    elapsed_s: float
    rplots_pdf_created: bool = False
    cwd: str | None = None
    script_path: str | None = None


def _packaged_theme_path() -> Path:
    res = files("scifig.resources").joinpath("r", "scifig_theme.R")
    try:
        candidate = Path(str(res)).resolve()
        if candidate.is_file():
            return candidate
    except OSError:
        pass
    tmp_dir = Path(tempfile.gettempdir()) / "scifig_r_theme"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    fallback = tmp_dir / "scifig_theme.R"
    content = resource_text("r/scifig_theme.R")
    if not fallback.is_file() or fallback.read_text(encoding="utf-8") != content:
        fallback.write_text(content, encoding="utf-8")
    return fallback.resolve()


def _font_family_from_tokens(tokens_path: Path | None) -> str:
    if tokens_path is not None and tokens_path.is_file():
        try:
            payload = json.loads(tokens_path.read_text(encoding="utf-8"))
            fam = ((payload or {}).get("typography") or {}).get("resolved_family")
            if isinstance(fam, str) and fam.strip():
                return fam.strip()
        except (OSError, json.JSONDecodeError, TypeError):
            pass
    return str(resolve_sans_font()["family"])


def run_r_script(
    script_path: str | Path,
    tokens_path: str | Path | None = None,
    args: Sequence[str] = (),
    cwd: str | Path | None = None,
    env_extra: Mapping[str, str] | None = None,
    use_renv: bool = True,
    timeout: int = 120,
    forbid_rplots_pdf: bool = True,
    *,
    rscript: str | Path | None = None,
    theme_path: str | Path | None = None,
) -> RRunResult:
    """Run an external R script with scifig env variables and stray ``Rplots.pdf`` detection."""

    script = Path(script_path).resolve()
    if not script.is_file():
        raise FileNotFoundError(f"R script not found: {script}")

    run_cwd = Path(cwd).resolve() if cwd is not None else script.parent

    if rscript is not None:
        rscript_cand = Path(rscript)
        rscript_exe = str(rscript_cand) if rscript_cand.is_file() else shutil.which(str(rscript))
    else:
        rscript_exe = shutil.which("Rscript")

    if not rscript_exe:
        raise RScriptExecutionError("Rscript executable not found on PATH.")

    renv_present = (run_cwd / "renv.lock").is_file() or (run_cwd / "renv" / "activate.R").is_file()
    if use_renv and renv_present:
        cmd = [rscript_exe, "--no-save", "--no-restore", str(script), *(str(a) for a in args)]
    else:
        cmd = [
            rscript_exe,
            "--no-save",
            "--no-restore",
            "--no-site-file",
            "--no-init-file",
            str(script),
            *(str(a) for a in args),
        ]

    env = dict(os.environ)

    resolved_tokens = Path(tokens_path).resolve() if tokens_path is not None else None
    if resolved_tokens is not None:
        env["SCIFIG_TOKENS_PATH"] = str(resolved_tokens)

    if theme_path is not None:
        resolved_theme = Path(theme_path).resolve()
    elif resolved_tokens is not None and (resolved_tokens.parent / "scifig_theme.R").is_file():
        resolved_theme = (resolved_tokens.parent / "scifig_theme.R").resolve()
    else:
        resolved_theme = _packaged_theme_path()
    env["SCIFIG_THEME_R"] = str(resolved_theme)
    env["SCIFIG_FONT_FAMILY"] = _font_family_from_tokens(resolved_tokens)

    if env_extra:
        for k, v in env_extra.items():
            env[str(k)] = str(v)

    rplots_pdf = run_cwd / "Rplots.pdf"
    existed_before = rplots_pdf.exists()
    mtime_before = rplots_pdf.stat().st_mtime_ns if existed_before else None

    t0 = time.monotonic()
    try:
        proc = subprocess.run(
            cmd,
            cwd=str(run_cwd),
            env=env,
            capture_output=True,
            text=True,
            check=False,
            timeout=timeout,
        )
    except subprocess.TimeoutExpired as exc:
        elapsed = time.monotonic() - t0
        raise RScriptExecutionError(
            f"R script {script.name} timed out after {timeout}s",
            command=tuple(cmd),
            stdout=str(exc.stdout or ""),
            stderr=str(exc.stderr or ""),
        ) from exc

    elapsed = time.monotonic() - t0

    rplots_created = False
    if rplots_pdf.exists():
        if not existed_before:
            rplots_created = True
        else:
            try:
                rplots_created = rplots_pdf.stat().st_mtime_ns != mtime_before
            except OSError:
                rplots_created = True

    if proc.returncode != 0:
        if rplots_created and forbid_rplots_pdf:
            rplots_pdf.unlink(missing_ok=True)
        detail = (proc.stderr or proc.stdout or "").strip()
        raise RScriptExecutionError(
            f"R script {script.name} exited with code {proc.returncode}: {detail}",
            returncode=proc.returncode,
            stdout=proc.stdout,
            stderr=proc.stderr,
            command=tuple(cmd),
            rplots_pdf_created=rplots_created,
        )

    if rplots_created and forbid_rplots_pdf:
        rplots_pdf.unlink(missing_ok=True)
        raise RScriptExecutionError(
            f"R script {script.name} created stray Rplots.pdf in {run_cwd} (cleaned up). "
            "Open an explicit graphics device (e.g. scifig_save_svg / svglite / cairo_pdf) before drawing.",
            returncode=proc.returncode,
            stdout=proc.stdout,
            stderr=proc.stderr,
            command=tuple(cmd),
            rplots_pdf_created=True,
        )

    return RRunResult(
        ok=True,
        returncode=proc.returncode,
        command=tuple(cmd),
        stdout=proc.stdout,
        stderr=proc.stderr,
        elapsed_s=elapsed,
        rplots_pdf_created=rplots_created,
        cwd=str(run_cwd),
        script_path=str(script),
    )
