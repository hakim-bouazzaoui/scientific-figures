# Biomedical Statistics & Experimental Plotting Reference

This guide defines the biostatistical workflow, integrity rules, and visual conventions for `scientific-figures` across experimental biology, clinical/oncology research, and genomics.

It is an original clean-room synthesis inspired by methodological conventions from `prism-plot`, `ggprism`, `ggpubr`, `tidyplots`, and `statannotations` without copying upstream code or adding proprietary/GPL dependencies (see `docs/REFERENCE_SOURCES.md` and `docs/LICENSES_AND_ASSETS.md`).

---

## 1. End-to-End Reproducible Pipeline

Keep statistical computation strictly separated from plotting so analyses remain auditable, reusable across media, and interoperable with external R or Python pipelines:

```mermaid
flowchart LR
    Raw["Raw data + experimental design"] --> RunStats["Statistical analysis (scifig stats or R)"]
    RunStats --> JSON["Validated stats.json"]
    JSON --> Plots["Composable Axes primitives (scifig.plots)"]
    Plots --> Multi["Composition (Fignimble / render)"]
    Multi --> Lock["QC + SHA-256 manifest (audit & manifest)"]
```

---

## 2. Seven Statistical Integrity Invariants

1. **Identify the experimental unit first**: Distinguish biological replicates ($N$) from technical replicates ($n$). Never pool technical replicates as independent observations in a hypothesis test. For nested designs, use `make_superplot` (which computes grand summaries strictly across biological-replicate means) or fit an explicit mixed model.
2. **Always label uncertainty explicitly**: Every error bar, whisker, or shaded ribbon must explicitly declare whether it shows `SD`, `SEM`, `IQR`, `CI95`, or `range` — never an unlabeled error bar.
3. **Never auto-select a test solely from a normality test**: Do not gate Student/Welch vs Mann–Whitney automatically on a Shapiro–Wilk p-value. Choose parametric vs nonparametric methods from scientific scale, experimental design, and prior distributional knowledge, and justify the choice in the Figure Contract (`statistics.normality_gate_used: false`).
4. **Preserve complete statistical provenance**: Record per-group `n`, `evaluable_n`, `missing_n`, `excluded_n`, effect sizes with confidence intervals, both `p_raw` and `p_adjusted`, the multiplicity correction method, alternative hypothesis, analytical parameters, deterministic random seeds, and engine versions (`scipy`, `statsmodels`, `lifelines`, or external R).
5. **Never fabricate brackets or p-values**: Significance brackets (`add_stat_brackets`) accept only validated `stats.json` / `StatsResult` payloads or verified comparison records with finite numeric p-values in $[0, 1]$.
6. **Respect Nature/NEJM p-value conventions by domain**:
   - **Default (`explicit_p`)**: Display explicit p-values (`p = 0.031`, `p = 0.004`, `p < 0.001`, `p < 0.0001`).
   - **Survival and oncology (`domain_context` = `survival` or `oncology`)**: Explicit p-values are **mandatory**; star-only notation (`*`, `**`, `***`) is rejected by `format_pvalue`, `add_stat_brackets`, and `audit_statistics_contract`.
   - **Experimental biology (`domain_context` = `experimental`)**: Star notation (`ns`, `*` < 0.05, `**` < 0.01, `***` < 0.001, `****` < 0.0001) is available as an opt-in (`style="stars"` or `style="both"`).
7. **Genomics and clinical numerical hygiene**:
   - Distinguish `NA` / non-evaluable entries (excluded and counted explicitly via `na_excluded_n` / `evaluable_n`) from true negative/zero observations.
   - Never plot `padj == 0` or `p == 0` as `inf`: cap explicitly at a finite documented ceiling (`p_zero_cap`) with a distinct marker (`^`).
   - For dense GWAS Manhattan/QQ plots (`> 5000` points), rasterize background scatter clouds (`set_rasterized(True)`) while keeping axes, thresholds, labels, and top hits vector; always compute and display $\lambda_{\mathrm{GC}}$ on QQ plots.
   - For 96-channel SBS mutational spectra, distinguish missing trinucleotide channels from explicit zero counts and declare `counts` vs `frequency`.

---

## 3. Modular Optional Backends & External Model Imports

Core `scifig` installs only `jsonschema`, `matplotlib`, `numpy`, and `PyYAML`. Analytical backends are modular optional extras imported lazily:

- `pip install -e '.[stats]'` -> `scipy>=1.13`, `statsmodels>=0.14` (descriptive, 2-group, omnibus, post-hoc, multiplicity corrections, categorical, correlation, OLS/logistic regression, 4PL/3PL dose-response, Bland–Altman, Kappa, Shrout & Fleiss ICC).
- `pip install -e '.[survival]'` -> `lifelines>=0.29` (Kaplan–Meier with Greenwood/log-log 95% CI, 2-group and $k$-group log-rank tests, Cox proportional hazards).
- **Mixed models (LMM/GLMM) and differential omics (`DESeq2`, `edgeR`, `limma`)**: Do **not** force complex mixed models into a fragile Python wrapper. Run them in R (`lme4`/`lmerTest`/`emmeans`, `glmmTMB`, `DESeq2`, `edgeR`, `limma`) or an external script, export results to `stats.json` (or import via `import_external_stats`), validate with `scifig stats validate`, and feed directly into `scifig.plots` and `scifig manifest`.

### Method Selection Summary

| Family | Supported Methods | Key Provenance Notes |
|---|---|---|
| Descriptive | `mean`, `median`, `sd`, `sem`, `iqr`, `ci95`, `proportion_ci` (`wilson`, `clopper_pearson`) | Explicit `missing_n`; Wilson/exact CI for proportions (never Wald near 0/1) |
| Independent 2-group | `student_t`, `welch_t`, `mann_whitney` | Reports Cohen's $d$/Hedges' $g$ or Hodges–Lehmann/Cliff's $\delta$ + 95% CI |
| Paired 2-group | `paired_t`, `wilcoxon` | Aligns by subject ID; counts `excluded_incomplete_pairs`; rejects duplicate subject-state rows |
| Omnibus ($k \ge 3$) | `one_way_anova`, `welch_anova`, `kruskal_wallis`, `friedman` | Reports $\eta^2$, $\omega^2$, $\epsilon^2$, or Kendall's $W$ |
| Post-hoc | `tukey_hsd`, `dunnett` (explicit `control`), `dunn` (tie-corrected), `friedman_posthoc` | Preserves both `p_raw` and `p_adjusted` |
| Multiplicity corrections | `holm`, `bonferroni`, `fdr_bh` | Preserves `NaN` positions without shrinking family denominator silently |
| Categorical | `fisher_exact`, `chi2` (+ Cramér's $V$), `mcnemar` (exact & continuity-corrected) | Warns on expected counts $< 5$ in $\chi^2$; handles zero cells explicitly |
| Correlations | `pearson` (Fisher-$z$ CI), `spearman` | Reports `n_pairs` and `missing_n` |
| Regressions | `ols`, `logistic` (OR + 95% CI); `lmm`/`glmm` via `stats.json` import | Detects quasi-complete separation in logistic fits |
| Pharmacology | `4pl`, `3pl` Hill curves (`ic50`/`ec50`, `log10_ic50`, `pic50`, Hill slope, $R^2$) | Explicit `vehicle_handling` for `dose == 0`; rejects non-converged/flat fits |
| Survival | `kaplan_meier`, `logrank`, `cox_ph` | Lazy `lifelines`; explicit p-value mandatory |
| Agreement | `bland_altman`, `cohens_kappa` (unweighted/linear/quadratic), `icc` | **Explicit Shrout & Fleiss (1979) model required**: `ICC(1,1)`, `ICC(2,1)`, `ICC(3,1)`, `ICC(1,k)`, `ICC(2,k)`, `ICC(3,k)` |

---

## 4. Autonomous Agent CLI (`scifig stats`)

Agents can inspect available methods, execute analyses independently of plotting, validate external `stats.json` files, and link results into contracts and manifests:

```bash
# Discover all supported methods, flags, required columns, and LMM/GLMM import guidance
scifig stats list-methods

# Run statistical analyses and write schema-validated stats.json
scifig stats describe data.tsv --group group --value value --out stats.json
scifig stats compare data.tsv --method welch_t --group group --value value --out stats.json
scifig stats compare data.tsv --method one_way_anova --posthoc tukey_hsd --group group --value value --out stats.json
scifig stats categorical data.tsv --row arm --col response --method fisher_exact --out stats.json
scifig stats correlate data.tsv --x expr_a --y expr_b --method spearman --out stats.json
scifig stats regress data.tsv --y outcome --x dose --method ols --out stats.json
scifig stats dose-response data.tsv --dose conc --response viability --model 4pl --out stats.json
scifig stats survival km.tsv --analysis logrank --duration months --event event --group arm --out stats.json
scifig stats agreement ratings.tsv --method icc --icc-model "ICC(2,1)" --cols r1 r2 r3 r4 --out stats.json

# Validate an internally or externally generated stats.json (e.g. from R lme4)
scifig stats validate stats.json

# Bind into manifest and audit statistical integrity
scifig audit --contract contract.yaml --stats stats.json output.pdf output.png
scifig manifest contract.yaml --renderer matplotlib --stats stats.json --outputs output.pdf output.png --out manifest.json
```

---

## 5. Biomedical Domain Profile & Fignimble Composition

Set `style.domain_profile: "biomedical"` in `contract.yaml` (or `options.domain_profile: "biomedical"` in `render.yaml`) to enable clean-room biomedical defaults (outward ticks, open top/right spines, crisp errorbar/bracket weights, readable scatter alpha).

**Style precedence (lowest to highest)**:
`house` < `domain_profile` < `medium_profile` / `journal` preset < verified `journal_profile` < `paper_palette` < explicit `style_overrides`.

`domain_profile: biomedical` never locks palette colors, physical dimensions (`width_in`/`height_in`), or target-journal typography. All primitives in `scifig.plots` accept caller-owned `Axes` or use `subdivide_axes(target, ...)` without ever calling `plt.figure()`, making them directly reusable inside Fignimble `def draw(fig):` panels.
