---
name: scifig-codebase-analysis
description: >-
  Codebase impact and invariant mapping playbook for scientific-figures
  (scifig). Use before modifying schemas, renderer registries, templates, style
  precedence, R/CLI adapters, QC modules, or CLI commands.
---

# Scientific Figures Codebase Analysis Playbook

Before modifying shared architecture in `scientific-figures`, map every coupled file and invariant using the 6-Surface Ripple Checklist below.

## 1. The 6-Surface Ripple Checklist

| Surface | Canonical Sources | Packaged Mirrors / Coupled Code | Guardrail Tests |
| :--- | :--- | :--- | :--- |
| **1. Renderer Registry & Routing** | `assets/render_registry.json`, `assets/r_packages_registry.json` | `src/scifig/resources/render_registry.json`, `src/scifig/resources/r_packages_registry.json`, `src/scifig/registry.py`, `src/scifig/adapters/__init__.py` (`PLANNERS`) | `tests/test_resources_sync.py`, `tests/test_adapters.py`, `e2e_tests/tier3/test_backward_compatibility_matrix.py` |
| **2. Template Catalog** | `templates/catalog.json` | `src/scifig/resources/template_catalog.json`, `src/scifig/templates.py`, `docs/TEMPLATES.md` | `tests/test_templates.py`, `e2e_tests/tier1/test_t1_genomics_qc_docs.py` (`test_f48_catalog_and_registry_complete_sync`) |
| **3. Schemas & Contracts** | `schemas/*.json` | `src/scifig/resources/*.json`, `src/scifig/contract.py`, `src/scifig/render_spec.py`, `src/scifig/manifest.py`, `src/scifig/stats/schema.py` | `tests/test_resources_sync.py`, `tests/test_m0_stats_schema_manifest.py` |
| **4. Styles & Tokens** | `styles/**/*.yaml`, `r/scifig_theme.R` | `src/scifig/resources/**/*.yaml`, `src/scifig/resources/r/scifig_theme.R`, `src/scifig/resource_loader.py`, `src/scifig/style.py`, `src/scifig/tokens.py` | `tests/test_domain_profile.py`, `e2e_tests/tier3/test_style_precedence_matrix.py` |
| **5. CLI, Public API & Wheel** | `pyproject.toml`, `src/scifig/__init__.py` | `src/scifig/{main_cli,cli,stats_cli,orchestration_cli}.py`, `src/scifig/{r,compose}/cli.py`, `docs/CLI.md` | `tests/test_cli_ux_and_preview.py`, `tests/test_resources_sync.py` (wheel inspection) |
| **6. Agent Guidance & Licenses** | `AGENTS.md`, `skills/scientific-figures/SKILL.md` | `prompts/editorial-figure-director.md`, `references/*.md`, `docs/LICENSES_AND_ASSETS.md`, `docs/QC.md` | `e2e_tests/tier2/test_t2_integrity_invariants.py` (`CR-01`, `CR-03`) |

## 2. Pre-Edit Inspection Protocol

1. Read `e2e_tests/tier3/` tests covering your target surface:
   - `test_backward_compatibility_matrix.py` (11 historical routes, 14 legacy templates, 5 core plot helpers, monkeypatch hooks, clean-room AST scan)
   - `test_fignimble_multiaxes_safety.py` (no `pyplot`, `AxesTarget` contract)
   - `test_provenance_audit_chain.py` (SHA-256 contract/palette/stats/manifest lock)
   - `test_stats_to_plot_pipeline.py` (`stats.json` -> plot -> audit)
   - `test_style_precedence_matrix.py` (7-layer precedence and non-locking domain rules)
2. Check `pyproject.toml` `[tool.setuptools.package-data]["scifig.resources"]` whenever introducing a new packaged file extension or subdirectory (e.g., `r/*.R`).
3. Verify external tool licenses (`CRAN` / `Bioconductor` / `PyPI`) before adding any new renderer or adapter, and record them in `docs/LICENSES_AND_ASSETS.md`.
4. Confirm canonical project state remains strictly under `.scifig/` (never `.claude/`, `.codex/`, or `.gemini/`).
