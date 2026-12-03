# Biomedical Statistics and Experimental Plotting Reference

This guide covers the statistical methods, integrity checks, and plotting conventions used across experimental biology, clinical oncology, and genomics in `scientific-figures`.

## 1. End-to-end reproducible workflow

Statistical analysis stays separate from plotting so results remain auditable, reusable across media, and easy to pair with external R or Python scripts:

```mermaid
flowchart LR
    Raw["Raw data and study design"] --> RunStats["Statistical analysis (scifig stats or R)"]
    RunStats --> JSON["Validated stats.json"]
    JSON --> Plots["Axes primitives (scifig.plots)"]
    Plots --> Multi["Layout (Fignimble or scifig render)"]
    Multi --> Lock["QC and SHA-256 manifest (audit and manifest)"]
```

## 2. Seven statistical integrity rules

1. **Identify the experimental unit first**: Distinguish biological replicates ($N$) from technical replicates ($n$). Do not pool technical replicates as independent observations in a hypothesis test. For nested designs, use `make_superplot` (which computes grand summaries across biological-replicate means) or fit an explicit mixed model.
2. **Label uncertainty explicitly**: Every error bar, whisker, or shaded band must state whether it shows `SD`, `SEM`, `IQR`, `CI95`, or `range`.
3. **Do not select a test from a normality pre-test**: Avoid gating Student/Welch vs Mann-Whitney automatically on a Shapiro-Wilk p-value. Choose parametric or nonparametric methods from the measurement scale, experimental design, and prior distributional behavior, and record `statistics.normality_gate_used: false` in the Figure Contract.
4. **Preserve statistical provenance**: Record per-group `n`, `evaluable_n`, `missing_n`, `excluded_n`, effect sizes with confidence intervals, both `p_raw` and `p_adjusted`, the multiplicity correction method, alternative hypothesis, analytical parameters, random seeds, and engine versions (`scipy`, `statsmodels`, `lifelines`, or external R).
5. **Never invent brackets or p-values**: Significance brackets (`add_stat_brackets`) require a validated `stats.json` / `StatsResult` payload or verified comparison records with finite numeric p-values in $[0, 1]$.
6. **Follow Nature/NEJM p-value formatting by domain**:
   - **Default (`explicit_p`)**: Print explicit p-values (`p = 0.031`, `p = 0.004`, `p < 0.001`).
   - **Survival and oncology (`domain_context` = `survival` or `oncology`)**: Explicit p-values are required; star-only notation (`*`, `**`, `***`) is rejected by `format_pvalue`, `add_stat_brackets`, and `audit_statistics_contract`.
   - **Experimental biology (`domain_context` = `experimental`)**: Star notation (`ns`, `*` < 0.05, `**` < 0.01, `***` < 0.001, `****` < 0.0001) is available as an opt-in via `style="stars"` or `style="both"`.
7. **Genomics and clinical numerical hygiene**:
   - Separate `NA` / non-evaluable entries (excluded and counted via `na_excluded_n` / `evaluable_n`) from true negative or zero counts.
   - Cap `padj == 0` or `p == 0` at a finite documented ceiling (`p_zero_cap`) with a distinct marker (`^`) instead of plotting `inf`.
   - On dense GWAS Manhattan/QQ plots (`> 5000` points), rasterize background scatter clouds (`set_rasterized(True)`) while keeping axes, thresholds, labels, and top hits vector; compute and display $\lambda_{\mathrm{GC}}$ on QQ plots.
   - For 96-channel SBS mutational spectra, separate missing trinucleotide channels from explicit zero counts and state whether values are `counts` or `frequency`.

## 3. Modular optional backends and external models

Core `scifig` installs only `jsonschema`, `matplotlib`, `numpy`, and `PyYAML`. Analytical packages install as optional extras and load only when invoked:

- `pip install -e '.[stats]'`: `scipy>=1.13`, `statsmodels>=0.14` (descriptive summaries, 2-group, omnibus, post-hoc, multiplicity corrections, categorical tests, correlation, OLS and logistic regression, 4PL/3PL dose-response, Bland-Altman, Kappa, Shrout and Fleiss ICC).
- `pip install -e '.[survival]'`: `lifelines>=0.29` (Kaplan-Meier with Greenwood/log-log 95% CI, 2-group and $k$-group log-rank tests, Cox proportional hazards).
- **Mixed models (LMM/GLMM) and differential omics (`DESeq2`, `edgeR`, `limma`)**: Fit mixed models and omics pipelines in R (`lme4`/`lmerTest`/`emmeans`, `glmmTMB`, `DESeq2`, `edgeR`, `limma`) or an external script, export to `stats.json` (or convert with `import_external_stats`), validate with `scifig stats validate`, and pass into `scifig.plots` and `scifig manifest`.

### Method selection summary

| Family | Supported methods | Provenance notes |
|---|---|---|
| Descriptive | `mean`, `median`, `sd`, `sem`, `iqr`, `ci95`, `proportion_ci` (`wilson`, `clopper_pearson`) | Explicit `missing_n`; Wilson or exact CI for proportions (never Wald near 0 or 1) |
| Independent 2-group | `student_t`, `welch_t`, `mann_whitney` | Reports Cohen's $d$/Hedges' $g$ or Hodges-Lehmann/Cliff's $\delta$ + 95% CI |
| Paired 2-group | `paired_t`, `wilcoxon` | Aligns by subject ID; counts `excluded_incomplete_pairs`; rejects duplicate subject-state rows |
| Omnibus ($k \ge 3$) | `one_way_anova`, `welch_anova`, `kruskal_wallis`, `friedman` | Reports $\eta^2$, $\omega^2$, $\epsilon^2$, or Kendall's $W$ |
| Post-hoc | `tukey_hsd`, `dunnett` (explicit `control`), `dunn` (tie-corrected), `friedman_posthoc` | Preserves both `p_raw` and `p_adjusted` |
| Multiplicity corrections | `holm`, `bonferroni`, `fdr_bh` | Preserves `NaN` entries without shrinking the evaluable denominator |
| Categorical | `fisher_exact`, `chi2` (+ Cramér's $V$), `mcnemar` (exact and continuity-corrected) | Warns on expected counts $< 5$ in $\chi^2$; records zero-cell fallback via `ci_kind` |
| Correlations | `pearson` (Fisher-$z$ CI), `spearman` | Reports `n_pairs` and `missing_n` |
| Regressions | `ols`, `logistic` (OR + 95% CI); `lmm`/`glmm` via `stats.json` import | Flags quasi-complete separation in logistic fits |
| Pharmacology | `4pl`, `3pl` Hill curves (`ic50`/`ec50`, `log10_ic50`, `pic50`, Hill slope, $R^2$) | Explicit `vehicle_handling` for `dose == 0`; rejects non-converged or flat fits |
| Survival | `kaplan_meier`, `logrank`, `cox_ph` | Lazy `lifelines`; explicit p-value mandatory |
| Agreement | `bland_altman`, `cohens_kappa` (unweighted/linear/quadratic), `icc` | Requires explicit Shrout and Fleiss (1979) model: `ICC(1,1)`, `ICC(2,1)`, `ICC(3,1)`, `ICC(1,k)`, `ICC(2,k)`, `ICC(3,k)` |

## 4. Command-line usage (`scifig stats`)

Run analyses separately from plotting, inspect supported options, and bind validated outputs into figure contracts and manifests:

```bash
# Discover supported methods, flags, required columns, and LMM/GLMM import notes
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

# Validate an internal or external stats.json file (such as R lme4 exports)
scifig stats validate stats.json

# Bind into manifest and check statistical provenance
scifig audit --contract contract.yaml --stats stats.json output.pdf output.png
scifig manifest contract.yaml --renderer matplotlib --stats stats.json --outputs output.pdf output.png --out manifest.json
```

## 5. Biomedical domain profile and Fignimble composition

Set `style.domain_profile: "biomedical"` in `contract.yaml` (or `options.domain_profile: "biomedical"` in `render.yaml`) to enable biomedical axis defaults (outward ticks, open top/right spines, crisp error-bar and bracket lineweights, readable scatter alpha).

**Style precedence (lowest to highest)**:
`house` < `domain_profile` < `medium_profile` / `journal` preset < verified `journal_profile` < `paper_palette` < explicit `style_overrides`.

`domain_profile: biomedical` never locks palette colors, physical dimensions (`width_in`/`height_in`), or target-journal typography. Every primitive in `scifig.plots` accepts caller-owned `Axes` or uses `subdivide_axes(target, ...)` without calling `plt.figure()`, so panels work standalone or inside Fignimble `def draw(fig):` layouts.

See `docs/REFERENCE_SOURCES.md` and `docs/LICENSES_AND_ASSETS.md` for upstream references and software licenses.
