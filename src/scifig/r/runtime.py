"""Single-probe R runtime, renv, Cairo/graphics capabilities, font, and package discovery.

Communicates strictly through an external ``Rscript`` subprocess (zero ``rpy2``).
"""

from __future__ import annotations

import hashlib
import json
import re
import shutil
import subprocess
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

_PROBE_BEGIN = "__SCIFIG_PROBE_JSON_BEGIN__"
_PROBE_END = "__SCIFIG_PROBE_JSON_END__"

# Self-contained base-R single-invocation probe (zero hard package dependencies;
# works even without jsonlite, and handles both systemfonts::match_fonts and match_font).
_R_PROBE_SCRIPT = r"""
.jstr <- function(x) {
  if (is.null(x) || length(x) == 0L || is.na(x[1])) return("null")
  s <- as.character(x[1])
  s <- gsub("\\", "\\\\", s, fixed = TRUE)
  s <- gsub("\"", "\\\"", s, fixed = TRUE)
  s <- gsub("\n", "\\n", s, fixed = TRUE)
  s <- gsub("\r", "\\r", s, fixed = TRUE)
  s <- gsub("\t", "\\t", s, fixed = TRUE)
  paste0("\"", s, "\"")
}
.jbool <- function(x) if (isTRUE(x)) "true" else "false"
.jarr <- function(v) {
  if (length(v) == 0L) return("[]")
  paste0("[", paste(vapply(v, .jstr, character(1)), collapse = ","), "]")
}
.jobj <- function(named_vals) {
  if (length(named_vals) == 0L) return("{}")
  nms <- names(named_vals)
  pairs <- vapply(seq_along(named_vals), function(i) paste0(.jstr(nms[i]), ":", named_vals[[i]]), character(1))
  paste0("{", paste(pairs, collapse = ","), "}")
}

r_ver <- paste(R.version$major, R.version$minor, sep = ".")
r_ver_str <- R.version.string
plat <- R.version$platform
libs <- .libPaths()
renv_act <- isTRUE("renv" %in% loadedNamespaces()) || any(grepl("renv", libs, fixed = TRUE))

caps_raw <- capabilities()
cap_val <- function(k) if (k %in% names(caps_raw)) isTRUE(caps_raw[[k]]) else FALSE
caps_map <- list(
  cairo = .jbool(cap_val("cairo")),
  png = .jbool(cap_val("png")),
  tiff = .jbool(cap_val("tiff")),
  jpeg = .jbool(cap_val("jpeg")),
  svg = .jbool(cap_val("svg") || cap_val("cairo")),
  X11 = .jbool(cap_val("X11"))
)

fonts_map <- list()
if (requireNamespace("systemfonts", quietly = TRUE)) {
  ns <- asNamespace("systemfonts")
  mf <- if (exists("match_fonts", envir = ns, inherits = FALSE)) {
    get("match_fonts", envir = ns)
  } else if (exists("match_font", envir = ns, inherits = FALSE)) {
    get("match_font", envir = ns)
  } else {
    NULL
  }
  if (!is.null(mf)) {
    for (cand in c("Arial", "Liberation Sans", "Helvetica", "DejaVu Sans")) {
      m <- tryCatch(mf(cand), error = function(e) NULL)
      if (!is.null(m) && !is.null(m$path) && length(m$path) > 0L && nzchar(m$path[1])) {
        fp <- as.character(m$path[1])
        bn <- basename(fp)
        bn_low <- tolower(bn)
        exact <- (cand == "Arial" && grepl("arial", bn_low, fixed = TRUE)) ||
                 (cand == "Liberation Sans" && grepl("liberation", bn_low, fixed = TRUE)) ||
                 (cand == "DejaVu Sans" && grepl("dejavu", bn_low, fixed = TRUE)) ||
                 (cand == "Helvetica" && grepl("helvetica", bn_low, fixed = TRUE))
        compat <- grepl("arial", bn_low, fixed = TRUE) || grepl("liberationsans", bn_low, fixed = TRUE)
        fonts_map[[cand]] <- .jobj(list(
          path = .jstr(fp),
          basename = .jstr(bn),
          exact_family = .jbool(exact),
          metric_compatible_arial = .jbool(compat)
        ))
      }
    }
  }
}

ip <- installed.packages(fields = character())[, c("Package", "Version"), drop = FALSE]
if (nrow(ip) > 0L) {
  keep <- !duplicated(ip[, "Package"])
  ip <- ip[keep, , drop = FALSE]
  pkg_vals <- as.list(vapply(ip[, "Version"], .jstr, character(1)))
  names(pkg_vals) <- ip[, "Package"]
} else {
  pkg_vals <- list()
}

payload <- .jobj(list(
  r_version = .jstr(r_ver),
  r_version_string = .jstr(r_ver_str),
  platform = .jstr(plat),
  lib_paths = .jarr(libs),
  renv_active = .jbool(renv_act),
  capabilities = .jobj(caps_map),
  fonts = .jobj(fonts_map),
  installed_packages = .jobj(pkg_vals)
))
cat("\n__SCIFIG_PROBE_JSON_BEGIN__\n", payload, "\n__SCIFIG_PROBE_JSON_END__\n", sep = "")
"""


@dataclass(frozen=True)
class RRuntimeInfo:
    """Snapshot of an external R installation, renv state, fonts, and packages."""

    available: bool
    rscript_path: str | None = None
    r_version: str | None = None
    r_version_tuple: tuple[int, ...] = ()
    r_version_string: str | None = None
    platform: str | None = None
    lib_paths: tuple[str, ...] = ()
    renv_detected: bool = False
    renv_active: bool = False
    renv_lock_path: str | None = None
    renv_lock_sha256: str | None = None
    capabilities: dict[str, bool] = field(default_factory=dict)
    fonts: dict[str, dict[str, Any]] = field(default_factory=dict)
    installed_packages: dict[str, str] = field(default_factory=dict)
    error: str | None = None

    def has_package(self, name: str) -> bool:
        return name in self.installed_packages

    def missing_packages(self, packages: Iterable[str]) -> list[str]:
        return [pkg for pkg in packages if pkg not in self.installed_packages]

    def to_dict(self) -> dict[str, Any]:
        return {
            "available": self.available,
            "rscript_path": self.rscript_path,
            "r_version": self.r_version,
            "r_version_tuple": list(self.r_version_tuple),
            "r_version_string": self.r_version_string,
            "platform": self.platform,
            "lib_paths": list(self.lib_paths),
            "renv_detected": self.renv_detected,
            "renv_active": self.renv_active,
            "renv_lock_path": self.renv_lock_path,
            "renv_lock_sha256": self.renv_lock_sha256,
            "capabilities": dict(self.capabilities),
            "fonts": dict(self.fonts),
            "installed_packages": dict(self.installed_packages),
            "error": self.error,
        }


def _parse_version_tuple(version_str: str | None) -> tuple[int, ...]:
    if not version_str:
        return ()
    return tuple(int(part) for part in re.findall(r"\d+", version_str))


def _extract_probe_json(stdout: str) -> dict[str, Any]:
    start = stdout.find(_PROBE_BEGIN)
    end = stdout.find(_PROBE_END, start + len(_PROBE_BEGIN)) if start != -1 else -1
    if start == -1 or end == -1:
        raise ValueError("Missing scifig R probe JSON delimiters in Rscript stdout")
    raw_json = stdout[start + len(_PROBE_BEGIN) : end].strip()
    parsed = json.loads(raw_json)
    if not isinstance(parsed, dict):
        raise ValueError("R probe JSON root must be an object")
    return parsed


def _resolve_rscript(rscript: str | Path | None) -> str | None:
    if rscript is not None:
        candidate = Path(rscript)
        if candidate.is_file():
            return str(candidate)
        return shutil.which(str(rscript))
    return shutil.which("Rscript")


def detect_r_runtime(
    project_root: str | Path = ".",
    rscript: str | Path | None = None,
    use_renv: bool = True,
    timeout: int = 15,
) -> RRuntimeInfo:
    """Detect external R runtime capabilities, fonts, renv, and packages in ONE probe."""

    root = Path(project_root).resolve()
    lock_path = root / "renv.lock"
    renv_activate = root / "renv" / "activate.R"
    renv_detected = lock_path.is_file() or renv_activate.is_file()
    renv_lock_path = str(lock_path) if lock_path.is_file() else None
    renv_lock_sha = (
        hashlib.sha256(lock_path.read_bytes()).hexdigest() if lock_path.is_file() else None
    )

    rscript_exe = _resolve_rscript(rscript)
    if not rscript_exe:
        return RRuntimeInfo(
            available=False,
            rscript_path=None,
            renv_detected=renv_detected,
            renv_active=False,
            renv_lock_path=renv_lock_path,
            renv_lock_sha256=renv_lock_sha,
            error="Rscript executable not found on PATH.",
        )

    if use_renv and renv_detected:
        cmd = [rscript_exe, "--no-save", "--no-restore", "-e", _R_PROBE_SCRIPT]
    else:
        cmd = [
            rscript_exe,
            "--no-save",
            "--no-restore",
            "--no-site-file",
            "--no-init-file",
            "-e",
            _R_PROBE_SCRIPT,
        ]

    try:
        proc = subprocess.run(
            cmd,
            cwd=str(root),
            capture_output=True,
            text=True,
            check=False,
            timeout=timeout,
        )
    except subprocess.TimeoutExpired:
        return RRuntimeInfo(
            available=False,
            rscript_path=rscript_exe,
            renv_detected=renv_detected,
            renv_active=False,
            renv_lock_path=renv_lock_path,
            renv_lock_sha256=renv_lock_sha,
            error=f"Rscript runtime probe timed out after {timeout}s.",
        )
    except OSError as exc:
        return RRuntimeInfo(
            available=False,
            rscript_path=rscript_exe,
            renv_detected=renv_detected,
            renv_active=False,
            renv_lock_path=renv_lock_path,
            renv_lock_sha256=renv_lock_sha,
            error=f"Failed to execute Rscript: {exc}",
        )

    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout or "").strip()
        return RRuntimeInfo(
            available=False,
            rscript_path=rscript_exe,
            renv_detected=renv_detected,
            renv_active=False,
            renv_lock_path=renv_lock_path,
            renv_lock_sha256=renv_lock_sha,
            error=f"Rscript runtime probe failed (exit {proc.returncode}): {detail}",
        )

    try:
        data = _extract_probe_json(proc.stdout)
    except (ValueError, json.JSONDecodeError) as exc:
        return RRuntimeInfo(
            available=False,
            rscript_path=rscript_exe,
            renv_detected=renv_detected,
            renv_active=False,
            renv_lock_path=renv_lock_path,
            renv_lock_sha256=renv_lock_sha,
            error=f"Could not parse Rscript runtime probe output: {exc}",
        )

    r_version = data.get("r_version")
    r_version_str = str(r_version) if r_version is not None else None
    raw_libs = data.get("lib_paths") or []
    raw_caps = data.get("capabilities") or {}
    raw_fonts = data.get("fonts") or {}
    raw_pkgs = data.get("installed_packages") or {}

    return RRuntimeInfo(
        available=True,
        rscript_path=rscript_exe,
        r_version=r_version_str,
        r_version_tuple=_parse_version_tuple(r_version_str),
        r_version_string=(
            str(data["r_version_string"]) if data.get("r_version_string") is not None else None
        ),
        platform=str(data["platform"]) if data.get("platform") is not None else None,
        lib_paths=tuple(str(p) for p in raw_libs),
        renv_detected=renv_detected,
        renv_active=bool(data.get("renv_active", False)),
        renv_lock_path=renv_lock_path,
        renv_lock_sha256=renv_lock_sha,
        capabilities={str(k): bool(v) for k, v in raw_caps.items()},
        fonts={
            str(k): dict(v)
            for k, v in raw_fonts.items()
            if isinstance(v, dict)
        },
        installed_packages={str(k): str(v) for k, v in raw_pkgs.items()},
        error=None,
    )
