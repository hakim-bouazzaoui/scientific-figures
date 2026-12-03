"""Shared opaque-box E2E test harness helpers for scientific-figures.

Provides:
- Subprocess CLI runner (`run_scifig_cli`) and lazy-dependency import blocker (`run_python_with_blocked_modules`)
- Session-cached resilient CLI flag & stats-method resolver (`resolve_cli_flag`, `resolve_stats_method`)
- Schema & provenance validators (`validate_stats_json_payload`, `sha256_file`)
- Rendered PDF/SVG/PNG & `scifig.qc` validators (`assert_valid_pdf`, `assert_valid_svg`, `assert_valid_png`, `assert_qc_clean`)
- Matplotlib artist, bracket anti-collision, headroom, rasterization, and figure-count safety helpers
- Static AST clean-room inspector (`assert_clean_room_source`)
"""

from __future__ import annotations

import ast
import contextlib
import hashlib
import inspect
import json
import os
import re
import struct
import subprocess
import sys
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Collection, Iterator, Mapping, Sequence


# ---------------------------------------------------------------------------
# Subprocess CLI & Lazy-Dependency Blocker Harness
# ---------------------------------------------------------------------------

_CLI_BOOTSTRAP = (
    "import sys; "
    "from scifig.main_cli import main; "
    "raise SystemExit(main(sys.argv[1:]))"
)


@dataclass(frozen=True)
class CLIResult:
    """Result of an isolated `scifig` CLI subprocess invocation."""

    returncode: int
    stdout: str
    stderr: str
    cmd: tuple[str, ...]
    cwd: Path

    def json_stdout(self) -> Any:
        """Parse stdout as strict UTF-8 JSON; fail with full diagnostic dump if invalid."""
        text = self.stdout.strip()
        assert text, (
            f"Expected JSON on stdout but got empty output.\n"
            f"cmd={self.cmd}\nrc={self.returncode}\nstderr={self.stderr!r}"
        )
        try:
            return json.loads(text)
        except json.JSONDecodeError as exc:
            raise AssertionError(
                f"Invalid JSON on stdout ({exc}):\n"
                f"cmd={self.cmd}\nrc={self.returncode}\n"
                f"stdout={self.stdout!r}\nstderr={self.stderr!r}"
            ) from exc

    def json_stderr(self) -> dict[str, Any]:
        """Parse stderr as JSON error payload and verify keys {'ok': False, 'error': str}."""
        text = self.stderr.strip()
        assert text, (
            f"Expected JSON error on stderr but got empty stderr.\n"
            f"cmd={self.cmd}\nrc={self.returncode}\nstdout={self.stdout!r}"
        )
        try:
            payload = json.loads(text)
        except json.JSONDecodeError as exc:
            raise AssertionError(
                f"Invalid JSON on stderr ({exc}):\n"
                f"cmd={self.cmd}\nrc={self.returncode}\n"
                f"stdout={self.stdout!r}\nstderr={self.stderr!r}"
            ) from exc
        assert isinstance(payload, dict), f"Expected dict stderr JSON, got {type(payload)}: {payload!r}"
        assert payload.get("ok") is False, f"Expected ok=False in stderr payload: {payload!r}"
        assert isinstance(payload.get("error"), str) and payload["error"].strip(), (
            f"Expected non-empty error string in stderr payload: {payload!r}"
        )
        return payload

    def assert_ok(self) -> Any:
        """Assert returncode == 0, valid JSON stdout, and return parsed payload."""
        assert self.returncode == 0, (
            f"CLI command failed with rc={self.returncode}.\n"
            f"cmd={self.cmd}\nstdout={self.stdout!r}\nstderr={self.stderr!r}"
        )
        return self.json_stdout()

    def assert_error(
        self,
        *,
        expected_code: int = 2,
        error_match: str | None = None,
    ) -> dict[str, Any]:
        """Assert error exit code (default 2) and parse JSON error payload from stderr or stdout."""
        assert self.returncode == expected_code, (
            f"Expected exit code {expected_code}, got {self.returncode}.\n"
            f"cmd={self.cmd}\nstdout={self.stdout!r}\nstderr={self.stderr!r}"
        )
        payload: dict[str, Any]
        if self.stderr.strip():
            try:
                parsed = json.loads(self.stderr.strip())
                if isinstance(parsed, dict):
                    payload = parsed
                else:
                    payload = {"ok": False, "error": self.stderr.strip()}
            except json.JSONDecodeError:
                payload = {"ok": False, "error": self.stderr.strip()}
        elif self.stdout.strip():
            try:
                parsed = json.loads(self.stdout.strip())
                if isinstance(parsed, dict):
                    payload = parsed
                else:
                    payload = {"ok": False, "error": self.stdout.strip()}
            except json.JSONDecodeError:
                payload = {"ok": False, "error": self.stdout.strip()}
        else:
            raise AssertionError(
                f"CLI exited with {self.returncode} without error message on stderr or stdout.\n"
                f"cmd={self.cmd}"
            )
        error_text = str(payload.get("error") or self.stderr or self.stdout)
        if error_match is not None:
            assert re.search(error_match, error_text, flags=re.IGNORECASE), (
                f"Error output did not match pattern {error_match!r}.\n"
                f"Actual error: {error_text!r}\npayload={payload!r}"
            )
        return payload


def run_scifig_cli(
    args: Sequence[str],
    *,
    cwd: Path,
    env_overrides: Mapping[str, str] | None = None,
    timeout: int = 60,
) -> CLIResult:
    """Invoke `scifig` CLI in an isolated subprocess with Agg backend and UTF-8 encoding."""
    cmd = (sys.executable, "-c", _CLI_BOOTSTRAP, *[str(a) for a in args])
    env = os.environ.copy()
    env["MPLBACKEND"] = "Agg"
    env["PYTHONUTF8"] = "1"
    if env_overrides:
        env.update(env_overrides)
    proc = subprocess.run(
        cmd,
        cwd=str(cwd),
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=timeout,
    )
    return CLIResult(
        returncode=proc.returncode,
        stdout=proc.stdout,
        stderr=proc.stderr,
        cmd=cmd,
        cwd=Path(cwd),
    )


def run_python_with_blocked_modules(
    code: str,
    *,
    blocked: Sequence[str],
    cwd: Path,
    timeout: int = 30,
) -> subprocess.CompletedProcess[str]:
    """Run Python snippet in a clean subprocess with `sys.meta_path` blocking `blocked` modules."""
    blocked_tuple = tuple(blocked)
    wrapper = (
        "import sys\n"
        f"_BLOCKED = {blocked_tuple!r}\n"
        "class _BlockFinder:\n"
        "    def find_spec(self, fullname, path=None, target=None):\n"
        "        root = fullname.split('.')[0]\n"
        "        if root in _BLOCKED or fullname in _BLOCKED:\n"
        "            raise ModuleNotFoundError(f\"Blocked optional module: {fullname}\", name=fullname)\n"
        "        return None\n"
        "sys.meta_path.insert(0, _BlockFinder())\n"
        "for _k in list(sys.modules):\n"
        "    if _k.split('.')[0] in _BLOCKED:\n"
        "        sys.modules.pop(_k, None)\n"
        + code
    )
    env = os.environ.copy()
    env["MPLBACKEND"] = "Agg"
    env["PYTHONUTF8"] = "1"
    return subprocess.run(
        [sys.executable, "-c", wrapper],
        cwd=str(cwd),
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=timeout,
    )


# ---------------------------------------------------------------------------
# Resilient Session-Cached CLI Flag & Method Alias Resolver
# ---------------------------------------------------------------------------

_CLI_HELP_CACHE: dict[tuple[str, ...], str] = {}
_STATS_METHODS_CACHE: dict[str, Any] = {}


def clear_cli_caches() -> None:
    """Clear cached CLI help and method catalog entries."""
    _CLI_HELP_CACHE.clear()
    _STATS_METHODS_CACHE.clear()


def get_cli_help(subcommand: Sequence[str], *, cwd: Path) -> str:
    """Fetch and cache `--help` text for a `scifig` subcommand."""
    key = tuple(subcommand)
    if key not in _CLI_HELP_CACHE:
        res = run_scifig_cli([*key, "--help"], cwd=cwd)
        assert res.returncode == 0, (
            f"Failed to fetch --help for {key}: rc={res.returncode}\n"
            f"stdout={res.stdout!r}\nstderr={res.stderr!r}"
        )
        _CLI_HELP_CACHE[key] = res.stdout + "\n" + res.stderr
    return _CLI_HELP_CACHE[key]


def resolve_optional_cli_flag(
    subcommand: Sequence[str],
    candidates: Sequence[str],
    *,
    cwd: Path,
) -> str | None:
    """Return the first candidate CLI flag present in `subcommand --help`, or None."""
    help_text = get_cli_help(subcommand, cwd=cwd)
    for flag in candidates:
        pattern = r"(?<![A-Za-z0-9_-])" + re.escape(flag) + r"(?:[\s,=\[\]\)]|$)"
        if re.search(pattern, help_text):
            return flag
    return None


def resolve_cli_flag(
    subcommand: Sequence[str],
    candidates: Sequence[str],
    *,
    cwd: Path,
) -> str:
    """Return the first matching CLI flag from `candidates`, failing with clear help output if none match."""
    found = resolve_optional_cli_flag(subcommand, candidates, cwd=cwd)
    if found is None:
        help_text = get_cli_help(subcommand, cwd=cwd)
        raise AssertionError(
            f"None of candidate CLI flags {list(candidates)!r} found in `scifig {' '.join(subcommand)} --help`.\n"
            f"Help output:\n{help_text}"
        )
    return found


def get_stats_methods_catalog(*, cwd: Path) -> dict[str, Any]:
    """Fetch and cache JSON output from `scifig stats list-methods`."""
    if "catalog" not in _STATS_METHODS_CACHE:
        res = run_scifig_cli(["stats", "list-methods"], cwd=cwd)
        payload = res.assert_ok()
        assert isinstance(payload, dict), f"Expected dict from list-methods, got {type(payload)}"
        _STATS_METHODS_CACHE["catalog"] = payload
    return _STATS_METHODS_CACHE["catalog"]


def _normalize_subcommand_key(name: str) -> str:
    return name.strip().lower().replace("_", "-")


def _scope_catalog_for_subcommand(catalog: Mapping[str, Any], subcommand: str) -> Any:
    """Scope a `list-methods` JSON payload to `subcommand` when structured by subcommand."""
    target = _normalize_subcommand_key(subcommand)
    # 1. Direct top-level key (e.g., {"compare": [...], "survival": [...]})
    for k, v in catalog.items():
        if isinstance(k, str) and _normalize_subcommand_key(k) == target:
            return v
    # 2. Nested container keyed or tagged by subcommand
    for container_key in ("subcommands", "commands", "methods", "by_subcommand", "categories"):
        container = catalog.get(container_key)
        if isinstance(container, Mapping):
            for k, v in container.items():
                if isinstance(k, str) and _normalize_subcommand_key(k) == target:
                    return v
        elif isinstance(container, list):
            scoped = [
                item
                for item in container
                if isinstance(item, Mapping)
                and any(
                    isinstance(item.get(field), str)
                    and _normalize_subcommand_key(item[field]) == target
                    for field in ("subcommand", "command", "cli_subcommand", "category")
                )
            ]
            if scoped:
                return scoped
    # 3. Fallback: flat / unstructured catalog
    return catalog


def _extract_method_tokens(obj: Any) -> set[str]:
    tokens: set[str] = set()
    if isinstance(obj, str):
        tokens.add(obj)
    elif isinstance(obj, Mapping):
        for k, v in obj.items():
            if isinstance(k, str):
                tokens.add(k)
            tokens.update(_extract_method_tokens(v))
    elif isinstance(obj, Sequence) and not isinstance(obj, (bytes, bytearray)):
        for item in obj:
            tokens.update(_extract_method_tokens(item))
    return tokens


def resolve_stats_method(
    subcommand: str,
    candidates: Sequence[str],
    *,
    cwd: Path,
) -> str:
    """Resolve a canonical `scifig stats <subcommand>` method name from `--help` or `list-methods`."""
    help_text = get_cli_help(["stats", subcommand], cwd=cwd)
    # 1. Check explicit choices in --help text (e.g. {student,welch,mann-whitney})
    choices_matches = re.findall(r"\{([^{}]+)\}", help_text)
    help_choices: set[str] = set()
    for block in choices_matches:
        for item in block.split(","):
            help_choices.add(item.strip())
    for cand in candidates:
        if cand in help_choices:
            return cand
    # 2. Check `list-methods` JSON tokens (scoped to subcommand when structured)
    try:
        catalog = get_stats_methods_catalog(cwd=cwd)
        scoped_catalog = _scope_catalog_for_subcommand(catalog, subcommand)
        catalog_tokens = _extract_method_tokens(scoped_catalog)
        for cand in candidates:
            if cand in catalog_tokens:
                return cand
    except AssertionError:
        pass
    # 3. Check raw --help word boundary
    for cand in candidates:
        if re.search(r"(?<![A-Za-z0-9_-])" + re.escape(cand) + r"(?![A-Za-z0-9_-])", help_text):
            return cand
    return candidates[0]


# ---------------------------------------------------------------------------
# Resilient Python API Invocation & Stats Payload Extractors
# ---------------------------------------------------------------------------


def call_with_supported_kwargs(
    fn: Callable[..., Any],
    *args: Any,
    alias_kwargs: Mapping[tuple[str, ...], Any] | None = None,
    required_alias_kwargs: Mapping[tuple[str, ...], Any] | None = None,
    **kwargs: Any,
) -> Any:
    """Call `fn(*args, ...)` preserving positional contract while filtering optional kwargs safely.

    Only parameters with kind `POSITIONAL_OR_KEYWORD` or `KEYWORD_ONLY` are eligible for
    keyword binding (never `POSITIONAL_ONLY` or `VAR_POSITIONAL`).

    - `alias_kwargs`: optional `{candidate_names_tuple: value}`; binds the first supported name
      (or `names[0]` if `fn` accepts `**kwargs`), otherwise omitted.
    - `required_alias_kwargs`: required `{candidate_names_tuple: value}`; fails loudly with
      `AssertionError` if none of the candidate names match and `fn` does not accept `**kwargs`.
    """
    sig = inspect.signature(fn)
    params = sig.parameters
    kw_param_names = {
        name
        for name, p in params.items()
        if p.kind in (inspect.Parameter.POSITIONAL_OR_KEYWORD, inspect.Parameter.KEYWORD_ONLY)
    }
    has_var_kw = any(p.kind == inspect.Parameter.VAR_KEYWORD for p in params.values())

    final_kwargs: dict[str, Any] = {}
    if required_alias_kwargs:
        for names, val in required_alias_kwargs.items():
            matched = next((n for n in names if n in kw_param_names), None)
            if matched is not None:
                final_kwargs[matched] = val
            elif has_var_kw and names:
                final_kwargs[names[0]] = val
            else:
                raise AssertionError(
                    f"Callable {getattr(fn, '__qualname__', fn)} does not accept any of "
                    f"required keyword aliases {tuple(names)!r}; "
                    f"supported keyword parameters: {sorted(kw_param_names)!r}"
                )

    if alias_kwargs:
        for names, val in alias_kwargs.items():
            matched = next((n for n in names if n in kw_param_names), None)
            if matched is not None:
                final_kwargs[matched] = val
            elif has_var_kw and names:
                final_kwargs[names[0]] = val

    for key, val in kwargs.items():
        if key in kw_param_names or has_var_kw:
            final_kwargs[key] = val

    return fn(*args, **final_kwargs)


def find_comparison(stats_payload: Mapping[str, Any], g1: str, g2: str) -> dict[str, Any]:
    """Find a pairwise comparison entry matching `(g1, g2)` in either order."""
    comparisons = stats_payload.get("comparisons") or []
    target = {str(g1), str(g2)}
    for comp in comparisons:
        pair = {str(comp.get("group1")), str(comp.get("group2"))}
        if pair == target:
            return dict(comp)
    raise AssertionError(
        f"Comparison between {g1!r} and {g2!r} not found in stats comparisons: {comparisons!r}"
    )


def find_descriptive(stats_payload: Mapping[str, Any], group: str | None = None) -> dict[str, Any]:
    """Find a descriptive entry matching `group` (or the sole entry if `group is None`)."""
    descriptives = stats_payload.get("descriptives") or []
    assert descriptives, f"Expected non-empty 'descriptives' in stats payload: {stats_payload!r}"
    if group is None:
        return dict(descriptives[0])
    for entry in descriptives:
        if str(entry.get("group")) == str(group):
            return dict(entry)
    raise AssertionError(f"Group {group!r} not found in descriptives: {descriptives!r}")


def first_not_none(*values: Any, default: Any = None) -> Any:
    """Return the first value in `values` that is not `None`, else `default`."""
    for val in values:
        if val is not None:
            return val
    return default


# ---------------------------------------------------------------------------
# Schema & Provenance Validators
# ---------------------------------------------------------------------------


def sha256_file(path: Path) -> str:
    """Compute lowercase hex SHA-256 digest of a file."""
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def validate_stats_json_payload(
    payload: Mapping[str, Any],
    *,
    repo_root: Path | None = None,
) -> None:
    """Validate a `stats.json` dict against `schemas/stats-result.schema.json` (Draft 2020-12)."""
    import jsonschema

    schema: dict[str, Any]
    if repo_root is not None and (repo_root / "schemas" / "stats-result.schema.json").exists():
        schema = json.loads(
            (repo_root / "schemas" / "stats-result.schema.json").read_text(encoding="utf-8")
        )
    else:
        from scifig.resource_loader import resource_json

        schema = resource_json("stats-result.schema.json")

    validator = jsonschema.Draft202012Validator(schema)
    errors = sorted(validator.iter_errors(dict(payload)), key=lambda e: list(e.path))
    assert not errors, (
        "stats.json failed Draft 2020-12 schema validation:\n"
        + "\n".join(f"  - {list(err.path)}: {err.message}" for err in errors)
    )


# ---------------------------------------------------------------------------
# Rendered File & QC Validators
# ---------------------------------------------------------------------------


def assert_valid_pdf(path: Path, *, min_bytes: int = 500) -> bytes:
    """Assert file exists, size >= min_bytes, starts with %PDF-, and ends with %%EOF."""
    assert path.exists(), f"Expected PDF file does not exist: {path}"
    data = path.read_bytes()
    assert len(data) >= min_bytes, f"PDF {path} too small ({len(data)} < {min_bytes} bytes)"
    assert data.startswith(b"%PDF-"), f"File {path} missing %PDF- header"
    assert b"%%EOF" in data[-1024:], f"File {path} missing %%EOF trailer"
    return data


def assert_valid_svg(path: Path, *, min_bytes: int = 300, require_text: bool = True) -> ET.Element:
    """Assert file exists, parses cleanly as SVG XML with viewBox, dimensions, and editable text."""
    assert path.exists(), f"Expected SVG file does not exist: {path}"
    raw = path.read_bytes()
    assert len(raw) >= min_bytes, f"SVG {path} too small ({len(raw)} < {min_bytes} bytes)"
    root = ET.fromstring(raw)
    local_tag = root.tag.split("}")[-1]
    assert local_tag == "svg", f"Expected <svg> root element, got <{local_tag}> in {path}"
    assert root.attrib.get("viewBox"), f"SVG {path} missing viewBox attribute"
    assert root.attrib.get("width") and root.attrib.get("height"), (
        f"SVG {path} missing explicit width/height attributes"
    )
    if require_text:
        text_nodes = [
            el for el in root.iter() if el.tag.split("}")[-1] in ("text", "tspan")
        ]
        extracted = "".join("".join(el.itertext()) for el in text_nodes).strip()
        assert extracted, f"SVG {path} contains no editable <text> content"
    return root


def assert_valid_png(
    path: Path,
    *,
    min_bytes: int = 500,
    expected_dpi: float | None = None,
    dpi_tol: float = 1.5,
) -> tuple[int, int]:
    """Assert file exists, starts with PNG signature, has positive IHDR dimensions, and optional DPI."""
    assert path.exists(), f"Expected PNG file does not exist: {path}"
    data = path.read_bytes()
    assert len(data) >= min_bytes, f"PNG {path} too small ({len(data)} < {min_bytes} bytes)"
    assert data.startswith(b"\x89PNG\r\n\x1a\n"), f"File {path} missing PNG signature"
    assert data[12:16] == b"IHDR", f"File {path} missing IHDR chunk"
    width, height = struct.unpack(">II", data[16:24])
    assert width > 0 and height > 0, f"Invalid PNG dimensions ({width}x{height}) in {path}"
    if expected_dpi is not None:
        from scifig.export import read_png_dpi

        dpi = read_png_dpi(path)
        assert dpi is not None, f"PNG {path} missing pHYs DPI metadata"
        dx, dy = dpi
        assert dx > 0.0 and dy > 0.0, (
            f"PNG {path} missing valid pHYs DPI metadata (read_png_dpi returned {dpi!r})"
        )
        assert abs(dx - expected_dpi) <= dpi_tol and abs(dy - expected_dpi) <= dpi_tol, (
            f"PNG {path} DPI {dpi} does not match expected {expected_dpi} ± {dpi_tol}"
        )
    return int(width), int(height)


def extract_pdf_text(path: Path) -> str:
    """Extract all UTF-8 text from a rendered PDF using PyMuPDF."""
    import pymupdf

    with pymupdf.open(str(path)) as doc:
        return "\n".join(page.get_text("text") for page in doc)


def extract_svg_text(path: Path) -> str:
    """Extract concatenated text from all <text>/<tspan> nodes of an SVG file."""
    root = ET.fromstring(path.read_bytes())
    parts: list[str] = []
    for elem in root.iter():
        if elem.tag.split("}")[-1] == "text":
            txt = "".join(elem.itertext()).strip()
            if txt:
                parts.append(txt)
    return "\n".join(parts)


def extract_axes_texts(ax: Any) -> list[str]:
    """Collect all rendered text strings on a Matplotlib Axes (texts, title, labels, ticks, legend)."""
    texts: list[str] = []
    for t in getattr(ax, "texts", ()):
        s = t.get_text().strip()
        if s:
            texts.append(s)
    for attr in ("get_title", "get_xlabel", "get_ylabel"):
        val = getattr(ax, attr)().strip()
        if val:
            texts.append(val)
    for t in ax.get_xticklabels() + ax.get_yticklabels():
        s = t.get_text().strip()
        if s:
            texts.append(s)
    leg = ax.get_legend()
    if leg is not None:
        if leg.get_title() is not None and leg.get_title().get_text().strip():
            texts.append(leg.get_title().get_text().strip())
        for t in leg.get_texts():
            s = t.get_text().strip()
            if s:
                texts.append(s)
    return texts


def assert_qc_clean(
    path: Path,
    *,
    allow_warnings: bool = False,
    forbid_codes: Collection[str] = (
        "replacement_glyph",
        "text_outside_page",
        "no_extractable_text",
        "missing_or_empty",
    ),
    min_dpi: float | None = None,
) -> dict[str, Any]:
    """Run `scifig.qc` auditor based on file suffix and assert clean QC findings."""
    from scifig import qc

    suffix = path.suffix.lower()
    if suffix == ".pdf":
        report = qc.audit_pdf(path)
    elif suffix == ".svg":
        report = qc.audit_svg(path)
    elif suffix in (".png", ".tif", ".tiff", ".jpg", ".jpeg"):
        report = qc.audit_raster(path, min_dpi=min_dpi)
    else:
        raise AssertionError(f"Unsupported output extension for QC audit: {path}")

    findings = report.get("findings", [])
    errors = [f for f in findings if f.get("severity") == "error"]
    assert not errors, f"QC errors in {path}: {errors!r}"

    forbidden_hits = [f for f in findings if f.get("code") in forbid_codes]
    assert not forbidden_hits, f"Forbidden QC findings in {path}: {forbidden_hits!r}"

    if not allow_warnings:
        warnings = [f for f in findings if f.get("severity") == "warning"]
        assert not warnings, f"Unexpected QC warnings in {path}: {warnings!r}"

    return report


# ---------------------------------------------------------------------------
# Matplotlib Artist, Geometry, Rasterization & Figure-Count Safety Helpers
# ---------------------------------------------------------------------------

_P_OP = r"(?:=|<=|>=|<|>|≤|≥)"
_P_NUM = (
    r"(?:[0-9]+(?:\.[0-9]+)?|\.[0-9]+)"
    r"(?:[eE][+-]?[0-9]+|\s*[×x]\s*10(?:\^?\{?[+-]?[0-9]+\}?|[⁻⁺]?[⁰¹²³⁴⁵⁶⁷⁸⁹]+))?"
)
_P_KEY = r"(?:p(?:[_.\-\s]?adj|[_.\-\s]?raw|[_.\-\s]?val(?:ue)?)?|adj\.?\s*p|q(?:[_.\-\s]?val(?:ue)?)?|fdr)"
_P_EXPR = rf"{_P_KEY}\s*{_P_OP}\s*{_P_NUM}"
_STAR_EXPR = r"(?:ns|n\.s\.|\*{1,4})"
_BRACKET_TEXT_RE = re.compile(
    rf"^(?:{_P_EXPR}|{_STAR_EXPR}|{_STAR_EXPR}\s*\(\s*{_P_EXPR}\s*\)|{_P_EXPR}\s*\(\s*{_STAR_EXPR}\s*\))$",
    re.IGNORECASE,
)


def _normalize_bracket_text(raw: str) -> str:
    txt = raw.strip()
    if len(txt) >= 2 and txt.startswith("$") and txt.endswith("$"):
        txt = txt[1:-1].strip()
    txt = re.sub(r"_\{(?:\\(?:mathrm|text|rm)\{)?([A-Za-z]+)\}?\}", r"_\1", txt)
    txt = re.sub(r"\\(?:leq|le)\b", "≤", txt)
    txt = re.sub(r"\\(?:geq|ge)\b", "≥", txt)
    txt = re.sub(r"\\times\b", "×", txt)
    return txt.strip()


def _is_bracket_text(text_artist: Any) -> bool:
    if getattr(text_artist, "_scifig_bracket", False):
        return True
    txt = _normalize_bracket_text(text_artist.get_text())
    if not txt:
        return False
    return bool(_BRACKET_TEXT_RE.match(txt))


def _find_bracket_lines(ax: Any) -> list[Any]:
    """Identify bracket Line2D artists (standard 4-point inverted-U or 2-point horizontal bars)."""
    bracket_lines: list[Any] = []
    for line in ax.lines:
        xdata = list(line.get_xdata())
        ydata = list(line.get_ydata())
        try:
            xs = [float(v) for v in xdata]
            ys = [float(v) for v in ydata]
        except (TypeError, ValueError):
            continue
        if len(xs) == 4 and len(ys) == 4:
            # Inverted-U bracket: [x1, x1, x2, x2] with y1 <= y_top == y_top >= y2 and x1 != x2
            if (
                abs(xs[0] - xs[1]) < 1e-6
                and abs(xs[2] - xs[3]) < 1e-6
                and abs(xs[2] - xs[0]) > 1e-6
                and abs(ys[1] - ys[2]) < 1e-6
                and ys[1] >= ys[0] - 1e-9
                and ys[2] >= ys[3] - 1e-9
            ):
                bracket_lines.append(line)
        elif len(xs) == 2 and len(ys) == 2:
            if abs(ys[0] - ys[1]) < 1e-6 and abs(xs[1] - xs[0]) > 1e-6:
                if getattr(line, "_scifig_bracket", False) or "bracket" in str(line.get_label()).lower():
                    bracket_lines.append(line)
    return bracket_lines


def _bboxes_overlap(
    a: tuple[float, float, float, float],
    b: tuple[float, float, float, float],
    pad: float = 0.0,
) -> bool:
    ax0, ay0, ax1, ay1 = a
    bx0, by0, bx1, by1 = b
    ix = min(ax1, bx1) - max(ax0, bx0) + pad
    iy = min(ay1, by1) - max(ay0, by0) + pad
    return ix > 0.0 and iy > 0.0


def assert_no_bracket_overlap(
    ax: Any,
    *,
    pad_px: float = 0.0,
    min_brackets: int = 1,
) -> list[tuple[float, float, float, float]]:
    """Draw canvas via Agg and assert zero display-space overlap among significance bracket texts."""
    fig = ax.figure
    fig.canvas.draw()
    renderer = fig.canvas.get_renderer()

    bracket_texts = [t for t in ax.texts if _is_bracket_text(t)]
    assert len(bracket_texts) >= min_brackets, (
        f"Expected at least {min_brackets} significance bracket text artist(s), "
        f"found {len(bracket_texts)}: {[t.get_text() for t in ax.texts]!r}"
    )

    boxes: list[tuple[float, float, float, float]] = []
    for t in bracket_texts:
        ext = t.get_window_extent(renderer=renderer)
        boxes.append((float(ext.x0), float(ext.y0), float(ext.x1), float(ext.y1)))

    for i in range(len(boxes)):
        for j in range(i + 1, len(boxes)):
            assert not _bboxes_overlap(boxes[i], boxes[j], pad=pad_px), (
                f"Overlapping significance bracket labels detected:\n"
                f"  Label {i}: {bracket_texts[i].get_text()!r} bbox={boxes[i]}\n"
                f"  Label {j}: {bracket_texts[j].get_text()!r} bbox={boxes[j]}"
            )

    # Check horizontal bracket segments have distinct vertical tiers if horizontally overlapping
    bracket_lines = _find_bracket_lines(ax)
    h_segments: list[tuple[float, float, float]] = []
    for line in bracket_lines:
        xs = [float(v) for v in line.get_xdata()]
        ys = [float(v) for v in line.get_ydata()]
        x_lo, x_hi = min(xs), max(xs)
        y_top = max(ys)
        h_segments.append((x_lo, x_hi, y_top))
    for i in range(len(h_segments)):
        for j in range(i + 1, len(h_segments)):
            x0a, x1a, ya = h_segments[i]
            x0b, x1b, yb = h_segments[j]
            horiz_overlap = min(x1a, x1b) - max(x0a, x0b) > 1e-6
            if horiz_overlap:
                assert abs(ya - yb) > 1e-6, (
                    f"Two horizontally overlapping brackets share identical y={ya}: "
                    f"({x0a}, {x1a}) and ({x0b}, {x1b})"
                )

    return boxes


def assert_y_headroom_contains_brackets(ax: Any, *, tol_px: float = 2.0) -> None:
    """Assert bracket vertices lie within `ax.get_ylim()` and bracket text fits inside axes headroom."""
    fig = ax.figure
    fig.canvas.draw()
    renderer = fig.canvas.get_renderer()
    ymin, ymax = ax.get_ylim()
    y_lo, y_hi = min(ymin, ymax), max(ymin, ymax)
    y_span = max(abs(y_hi - y_lo), 1e-9)

    bracket_lines = _find_bracket_lines(ax)
    for line in bracket_lines:
        for y in line.get_ydata():
            yv = float(y)
            assert y_lo - 1e-6 * y_span <= yv <= y_hi + 1e-6 * y_span, (
                f"Bracket line vertex y={yv} falls outside axis ylim=({ymin}, {ymax})"
            )

    ax_bbox = ax.get_window_extent(renderer=renderer)
    bracket_texts = [t for t in ax.texts if _is_bracket_text(t)]
    assert bracket_texts, f"No significance bracket texts found on axes: {[t.get_text() for t in ax.texts]!r}"
    for t in bracket_texts:
        pos_y = float(t.get_position()[1])
        # Check data-coordinate y (when using data transform directly)
        if t.get_transform() == ax.transData:
            assert y_lo - 1e-6 * y_span <= pos_y <= y_hi + 1e-6 * y_span, (
                f"Bracket label {t.get_text()!r} at data y={pos_y} exceeds axis ylim=({ymin}, {ymax})"
            )
        t_bbox = t.get_window_extent(renderer=renderer)
        assert t_bbox.y1 <= ax_bbox.y1 + tol_px, (
            f"Bracket label {t.get_text()!r} overflows axes top headroom: "
            f"text_top={t_bbox.y1:.2f} > ax_top+tol={ax_bbox.y1 + tol_px:.2f} "
            f"(ylim=({ymin}, {ymax}))"
        )
        assert t_bbox.y0 >= ax_bbox.y0 - tol_px, (
            f"Bracket label {t.get_text()!r} falls below axes bottom: "
            f"text_bottom={t_bbox.y0:.2f} < ax_bottom-tol={ax_bbox.y0 - tol_px:.2f}"
        )


def assert_dense_scatter_rasterized_vector_axes(
    ax: Any,
    *,
    min_points: int = 5000,
) -> None:
    """Assert dense scatter PathCollections (>= min_points) are rasterized while axes/lines/text stay vector."""
    total_dense_points = 0
    dense_collections = []
    for coll in ax.collections:
        offsets = getattr(coll, "get_offsets", lambda: [])()
        n_pts = len(offsets)
        if n_pts >= min_points:
            dense_collections.append(coll)
            total_dense_points += n_pts
            assert coll.get_rasterized() is True, (
                f"Dense PathCollection with {n_pts} points (>= {min_points}) MUST have rasterized=True"
            )

    # Also handle per-chromosome split PathCollections summing >= min_points
    if not dense_collections:
        all_pts = sum(len(getattr(c, "get_offsets", lambda: [])()) for c in ax.collections)
        assert all_pts >= min_points, (
            f"Expected >= {min_points} plotted scatter points across collections, found {all_pts}"
        )
        rasterized_pts = sum(
            len(getattr(c, "get_offsets", lambda: [])())
            for c in ax.collections
            if c.get_rasterized() is True
        )
        assert rasterized_pts >= min_points, (
            f"Dense scatter cloud ({all_pts} total points) was NOT rasterized "
            f"(only {rasterized_pts} points had rasterized=True)"
        )

    # Axes spines, labels, title, lines, and text must remain vector
    for spine in ax.spines.values():
        assert spine.get_rasterized() is False, "Axes spine must stay vector (rasterized=False)"
    assert ax.xaxis.label.get_rasterized() is False, "X-axis label must stay vector"
    assert ax.yaxis.label.get_rasterized() is False, "Y-axis label must stay vector"
    assert ax.title.get_rasterized() is False, "Axes title must stay vector"
    for line in ax.lines:
        assert line.get_rasterized() is False, f"Reference/threshold line {line!r} must stay vector"
    for txt in ax.texts:
        assert txt.get_rasterized() is False, f"Annotation text {txt.get_text()!r} must stay vector"


def assert_no_stray_figures(fn: Callable[..., Any], *args: Any, **kwargs: Any) -> Any:
    """Assert `fn(*args, **kwargs)` does not open any new Matplotlib pyplot figures."""
    import matplotlib.pyplot as plt

    before = set(plt.get_fignums())
    result = fn(*args, **kwargs)
    after = set(plt.get_fignums())
    leaked = after - before
    assert not leaked, (
        f"Function {getattr(fn, '__name__', fn)} leaked stray pyplot figure(s): {sorted(leaked)} "
        f"(before={sorted(before)}, after={sorted(after)})"
    )
    return result


@contextlib.contextmanager
def assert_no_plt_figure_calls() -> Iterator[None]:
    """Context manager monkey-patching `plt.figure` and `plt.subplots` to fail immediately if invoked."""
    import matplotlib.pyplot as plt

    orig_figure = plt.figure
    orig_subplots = plt.subplots

    def _forbid_figure(*_args: Any, **_kwargs: Any) -> Any:
        raise AssertionError("Forbidden plt.figure() call inside Fignimble-safe primitive")

    def _forbid_subplots(*_args: Any, **_kwargs: Any) -> Any:
        raise AssertionError("Forbidden plt.subplots() call inside Fignimble-safe primitive")

    plt.figure = _forbid_figure
    plt.subplots = _forbid_subplots
    try:
        yield
    finally:
        plt.figure = orig_figure
        plt.subplots = orig_subplots


# ---------------------------------------------------------------------------
# Clean-Room Static AST & Source Hygiene Inspector
# ---------------------------------------------------------------------------

PROHIBITED_GPL_MARKERS: tuple[str, ...] = (
    "GNU General Public License",
    "Free Software Foundation",
    "copied from ggprism",
    "copied from ggpubr",
    "This program is free software: you can redistribute it",
)

PROHIBITED_UPSTREAM_IMPORTS: tuple[str, ...] = (
    "prism_plot",
    "statannotations",
    "statannot",
    "ggprism",
    "ggpubr",
    "tidyplots",
)

PROHIBITED_SILENT_INSTALL_PATTERNS: tuple[str, ...] = (
    r"\bpip\s+install\b",
    r"\buv\s+pip\s+install\b",
    r"\bensurepip\b",
)


def _extract_call_string_literals(node: ast.Call) -> list[str]:
    literals: list[str] = []
    for sub in ast.walk(node):
        if isinstance(sub, ast.Constant) and isinstance(sub.value, str):
            literals.append(sub.value)
    return literals


def _dotted_name(node: ast.AST) -> str:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        parent = _dotted_name(node.value)
        return f"{parent}.{node.attr}" if parent else node.attr
    return ""


def assert_clean_room_source(repo_root: Path) -> None:
    """Static AST + text clean-room check across `src/scifig/**/*.py` and `styles/**/*.yaml`."""
    src_root = repo_root / "src" / "scifig"
    styles_root = repo_root / "styles"
    assert src_root.is_dir(), f"Missing src/scifig directory under {repo_root}"

    violations: list[str] = []

    for py_path in sorted(src_root.rglob("*.py")):
        rel = py_path.relative_to(repo_root)
        text = py_path.read_text(encoding="utf-8")

        for marker in PROHIBITED_GPL_MARKERS:
            if marker.lower() in text.lower():
                violations.append(f"{rel}: prohibited GPL/copied marker {marker!r}")

        tree = ast.parse(text, filename=str(py_path))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    root_mod = alias.name.split(".")[0]
                    if root_mod in PROHIBITED_UPSTREAM_IMPORTS:
                        violations.append(f"{rel}:{node.lineno}: prohibited import {alias.name!r}")
            elif isinstance(node, ast.ImportFrom):
                if node.module:
                    root_mod = node.module.split(".")[0]
                    if root_mod in PROHIBITED_UPSTREAM_IMPORTS:
                        violations.append(
                            f"{rel}:{node.lineno}: prohibited from-import {node.module!r}"
                        )
            elif isinstance(node, ast.Call):
                callee = _dotted_name(node.func)
                if callee in (
                    "subprocess.run",
                    "subprocess.Popen",
                    "subprocess.check_call",
                    "subprocess.check_output",
                    "subprocess.call",
                    "os.system",
                ):
                    joined = " ".join(_extract_call_string_literals(node))
                    if any(
                        re.search(pat, joined, re.IGNORECASE)
                        for pat in PROHIBITED_SILENT_INSTALL_PATTERNS
                    ) or (
                        "pip" in _extract_call_string_literals(node)
                        and "install" in _extract_call_string_literals(node)
                    ):
                        violations.append(
                            f"{rel}:{node.lineno}: prohibited silent package install via {callee}: {joined!r}"
                        )

    if styles_root.is_dir():
        for yaml_path in sorted(styles_root.rglob("*.yaml")):
            rel = yaml_path.relative_to(repo_root)
            text = yaml_path.read_text(encoding="utf-8")
            for marker in PROHIBITED_GPL_MARKERS:
                if marker.lower() in text.lower():
                    violations.append(f"{rel}: prohibited GPL/copied marker {marker!r}")

    assert not violations, "Clean-room source audit failed:\n" + "\n".join(f"  - {v}" for v in violations)
