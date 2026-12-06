---
name: scifig-safe-refactoring
description: >-
  Safe incremental refactoring and backward-compatibility playbook for
  scientific-figures (scifig). Use when splitting large modules (e.g. qc.py,
  templates.py), unifying style/token resolution, upgrading adapters, or
  evolving schemas and routing without breaking existing callers or tests.
---

# Scientific Figures Safe Refactoring Playbook

Apply these six non-negotiable invariants whenever refactoring existing code in `scientific-figures`.

## 1. Strangler-Package Extraction with Exact Re-Exports

When splitting a large module (e.g. `src/scifig/qc.py` -> `src/scifig/qc/`):
1. Preserve 100% of public and test-imported symbol names in `<pkg>/__init__.py` (`__all__` plus helper functions imported directly by tests).
2. Assert exact symbol identity across re-export layers (`scifig.audit_pdf is scifig.qc.audit_pdf`).
3. Delete the old `.py` monolith in the same step so Python never shadows the package, and update `tests/test_resources_sync.py` to assert the old `.py` is absent from the built wheel while every new submodule is present.

## 2. Backward-Compatible Signatures & Default Routes

- **Never break existing `scifig route <figure_type>` defaults** tested in `e2e_tests/tier3/test_backward_compatibility_matrix.py` and `e2e_tests/tier1/test_t1_genomics_qc_docs.py`. New backends register as `"adapter-available"` (or claim new distinct `figure_types`), while explicit `--preferred <renderer>` or project backend preference unlocks cross-backend routing.
- **Keep new strict/advisory QC rules additive or opt-in** when existing tests depend on legacy fixtures (e.g., `editorial: bool = False`, `check_parity: bool = False`).
- **Keep schema changes strictly additive** (new optional properties only; never reject valid v1 `contract.yaml` with `statistics: {}` or v1 `render.yaml`).

## 3. Single Source of Truth (Zero Duplicated Constants)

Consolidate duplicated rule tables (such as `_DOMAIN_FORBIDDEN_RC_KEYS` across `style.py` and `fignimble_runner.py`, or valid output formats across `cli.py`, `templates.py`, and schemas) into a single canonical module imported by all consumers.

## 4. Lazy Optional Dependency Boundary

- Core `import scifig`, `scifig.qc.audit_svg`, `scifig.registry`, and `scifig.tokens` MUST work with only `jsonschema`, `matplotlib`, `numpy`, and `PyYAML`.
- Never place top-level imports of `scipy`, `statsmodels`, `lifelines`, `PIL`, `pymupdf`, `cairosvg`, `resvg_py`, `python-pptx`, or `fignimble` in core modules; guard them inside functions with actionable error messages.
- Never import `matplotlib.pyplot` inside `src/scifig/plots/*`.

## 5. Clean-Room & External Subprocess Discipline (`CR-01`, `CR-03`)

- Communicate with R strictly via `Rscript` subprocess adapters and JSON/YAML token files. Never import `rpy2` or copy/vendor code from GPL/AGPL/CC-BY-NC upstream projects.
- Never invoke `pip install`, `conda install`, `install.packages()`, or `BiocManager::install()` automatically. Emit read-only install plans instead.

## 6. Atomic Resource Mirroring & Incremental Verification

- Mirror every change in `assets/`, `schemas/`, `styles/`, `templates/`, or `r/` to `src/scifig/resources/` via `python3 scripts/sync_resources.py` in the exact same commit.
- Run the full 5-command gate (`compileall`, `ruff`, `test_resources_sync.py`, `tests/`, `e2e_tests/`) after every single phase before moving to the next.
