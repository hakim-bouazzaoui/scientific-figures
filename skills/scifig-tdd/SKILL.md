---
name: scifig-tdd
description: >-
  Test-driven development playbook for scientific-figures (scifig). Use when
  implementing or modifying statistical methods, plotting primitives, R or CLI
  adapters, SVG compositors, templates, or QC auditors.
---

# Scientific Figures TDD Playbook

Follow strict **Red -> Green -> Refactor** discipline on every non-trivial change inside `scientific-figures`.

## 1. Establish a Green Baseline First

Before editing code, confirm the existing verification matrix passes in `.venv`:

```bash
.venv/bin/python -m compileall -q src tests examples
.venv/bin/ruff check --select F,E9 src tests e2e_tests examples
.venv/bin/pytest -q tests/test_resources_sync.py
.venv/bin/pytest -q tests/
```

## 2. Write Failing Tests First (RED)

Choose the test layer matching the subsystem you are changing:

1. **Biostatistics (`src/scifig/stats/`)**:
   - Write numerical reference checks against `scipy`/`statsmodels`/`lifelines` directly.
   - Cover missingness (`NA`/`NaN` excluded cleanly, never coerced to `0`), singleton groups, exact `p == 0`, zero-cell contingency tables, and `normality_gate_used: false`.
   - Validate every payload against `schemas/stats-result.schema.json`.
2. **Matplotlib Primitives (`src/scifig/plots/`)**:
   - Test both standalone `Figure` and Fignimble `Axes`/`SubplotSpec` multi-axes rendering.
   - Assert `matplotlib.pyplot` is never imported inside `src/scifig/plots/*`.
   - Assert `survival`/`oncology` contexts reject star-only p-value notation.
3. **External R / CLI Adapters (`src/scifig/adapters/`, `src/scifig/r/`, `src/scifig/compose/`)**:
   - **Plan-only & mocked unit tests (always run in CI)**: test script/config generation, `dependency_findings()`, missing executable errors, and non-zero exit propagation using monkeypatched `shutil.which` + `subprocess.run`. Never depend on R or `nf-metro` being installed for core unit tests.
   - **Guarded live integration tests**: mark with `@pytest.mark.requires_r(...)`, `@pytest.mark.requires_nf_metro`, or `@pytest.mark.requires_svg_render` so environments without those tools skip cleanly while full CI jobs execute real renders and verify outputs.
4. **QC & Format Parity (`src/scifig/qc/`)**:
   - Write paired **defect fixture** (asserting exact finding `code` and `severity`) and **clean fixture** (asserting `findings == []`) tests, plus false-positive immunity tests (e.g., CLI flags `--only_analysis`, math expressions `|log2FC|`, chromosome labels `chrX`/`XX`).

Confirm the new tests fail for the expected reason before writing production code.

## 3. Implement Minimal Green Code (GREEN)

- Keep core dependencies strictly limited to `jsonschema`, `matplotlib`, `numpy`, and `PyYAML`.
- Guard every optional dependency (`scipy`, `statsmodels`, `lifelines`, `PIL`, `pymupdf`, `cairosvg`, `resvg_py`, `python-pptx`) behind lazy imports.
- Never silently install Python, R, or system packages (`CR-03` clean-room invariant) and never import `rpy2` or vendor GPL code (`CR-01`).
- If you edit `assets/`, `schemas/`, `styles/`, `templates/`, or `r/`, run `python3 scripts/sync_resources.py` immediately and verify `tests/test_resources_sync.py`.

## 4. Refactor and Run the Full Gate (REFACTOR)

```bash
.venv/bin/python -m compileall -q src tests examples
.venv/bin/ruff check --select F,E9 src tests e2e_tests examples
.venv/bin/pytest -q --strict-markers tests/test_resources_sync.py
.venv/bin/pytest -q --strict-markers tests/
.venv/bin/pytest -q --strict-markers e2e_tests/
```

For visual or compositor changes, also inspect at least one real rendered 300-DPI PNG visually before considering the task complete.
