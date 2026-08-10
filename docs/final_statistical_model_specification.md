# Final Statistical Model Specification

## Status, scope, and prespecification boundary

This document freezes the inferential hierarchy for the final NYC Yellow Taxi
and extreme-weather project before any final taxi-weather dataset is assembled
or analyzed. It is a documentation and calendar-design checkpoint only.

At the time this specification was written:

- no final taxi-weather join had been performed;
- no final regression had been fitted;
- no weather-demand coefficient, confidence interval, correlation, or
  inferential p-value had been calculated; and
- no model choice in this document was informed by a final taxi outcome result.

The approved starting point is Git commit
`cc6237419620d52ffccece98c91998e3a724d6f3` on the new branch
`statistical-analysis-design`.

The frozen upstream sources of truth remain:

- `docs/final_cleaning_specification.md`;
- `docs/final_tip_estimand_decision.md`;
- `docs/final_weather_design_specification.md`;
- `docs/final_weather_variable_specification.md`;
- `data/processed/taxi_daily_primary_2024.csv`;
- `data/processed/taxi_daily_stage1_strict_2024.csv`;
- `data/processed/weather_daily_final_2024.csv`; and
- the original Stage-1 notebook and presentation.

The official final-project instructions require an English article of at most
eight pages, a reproducible GitHub repository, clear Methods, Results, and
Discussion sections, appropriate course concepts, and readable figures and
tables. The successful example paper was used as a structural reference, not
as a statistical template. Course notebooks were used to align terminology and
implementation style for regression, adjusted R-squared, VIF, categorical
variables, interactions, nonlinearity, multiple testing, correlations,
autocorrelation diagnostics, and Mann-Whitney testing. Their data and
conclusions are not part of this project.

## 1. Scientific estimand and inferential unit

The inferential unit is **one New York City calendar day**. The expected final
sample is exactly 366 city-days from `2024-01-01` through `2024-12-31`, sorted
by date with one row per date.

The approximately 41.17 million eligible taxi trips improve the precision of
the daily aggregate outcomes. They do **not** constitute approximately 41
million independent weather observations. Weather varies at the city-day
level, and statistical inference is based on the 366 daily observations.

No primary model is weighted by the number of trips contributing to a daily
outcome. Outcome-specific daily denominators remain important data-quality and
precision diagnostics, but they do not create additional independent days.

The target language is **adjusted association** or **association after
controlling for calendar factors**, not causal effect.

## 2. Primary outcome and transformation

The primary outcome is `daily_trips` from the final validated primary taxi
layer. The modeled outcome is

```text
log_daily_trips = ln(daily_trips)
```

The natural logarithm is used, not `log1p`, because validated daily trip counts
are strictly positive. The transformation preserves continuity with Stage 1,
stabilizes multiplicative demand differences, and permits weather coefficients
to be interpreted as proportional associations.

For a binary or linear continuous coefficient `beta`, the reported exact
percentage association is

```text
100 * (exp(beta) - 1)
```

The lower and upper confidence-interval endpoints are transformed with the
same function. The approximation `100 * beta` may be mentioned only as an
intuition for small coefficients; tables use the exact transformation.

## 3. Primary binary demand model

The confirmatory model is

```text
log_daily_trips_d = beta_0
                  + beta_rain * extreme_rain_d
                  + beta_wind * extreme_wind_d
                  + beta_snow * snow_day_d
                  + beta_heat * extreme_heat_d
                  + beta_cold * extreme_cold_d
                  + calendar month fixed effects
                  + day-of-week fixed effects
                  + beta_special * is_calendar_special_day_d
                  + error_d
```

The five event indicators come unchanged from the frozen primary mean-composite
weather layer:

```text
extreme_rain
extreme_wind
snow_day
extreme_heat
extreme_cold
```

The exact intended formula-interface representation is:

```python
PRIMARY_FORMULA = (
    "log_daily_trips ~ extreme_rain + extreme_wind + snow_day "
    "+ extreme_heat + extreme_cold "
    "+ C(month, Treatment(reference=1)) "
    "+ C(day_of_week_num, Treatment(reference=0)) "
    "+ is_calendar_special_day"
)
```

The implementation must validate the 366-row calendar, strict positivity of
`daily_trips`, complete model fields, unique dates, and full-rank treatment-coded
design matrix before fitting.

## 4. Calendar controls

The primary calendar controls are fixed as follows:

1. Calendar month as a categorical fixed effect, with January (`month == 1`)
   as the reference category.
2. Day of week as a categorical fixed effect, with Monday
   (`day_of_week_num == 0`) as the reference category. Tuesday through Sunday
   receive treatment-coded indicators.
3. One deterministic binary control named `is_calendar_special_day`, based on
   the explicit 17-date list in Section 5.

The numerical ordering of month or weekday must never be treated as a linear
trend. The implementation must use explicit treatment coding and verify the
reference levels.

`is_weekend` is defined for interaction support and exploratory interaction
models, but it is not a separate primary-model main effect. With complete
day-of-week fixed effects, the Saturday/Sunday indicator is exactly spanned by
the weekday indicators.

## 5. Frozen 2024 special-calendar-day list

The Stage-1 source code constructed
`holidays.UnitedStates(state="NY", years=2024)` and then added `2024-11-29`,
`2024-12-24`, and `2024-12-31`. The notebook recorded 17 flagged dates. The
final analysis freezes those dates explicitly and will not depend silently on a
future `holidays` package version.

The final control is:

```text
is_calendar_special_day = 1 when date is in the table below; 0 otherwise.
```

| Date | Frozen label | NY holiday-calendar entry | Manually added Stage-1 special day |
|---|---|---:|---:|
| 2024-01-01 | New Year's Day | Yes | No |
| 2024-01-15 | Martin Luther King Jr. Day | Yes | No |
| 2024-02-12 | Lincoln's Birthday | Yes | No |
| 2024-02-15 | Susan B. Anthony Day | Yes | No |
| 2024-02-19 | Washington's Birthday | Yes | No |
| 2024-05-27 | Memorial Day | Yes | No |
| 2024-06-19 | Juneteenth National Independence Day | Yes | No |
| 2024-07-04 | Independence Day | Yes | No |
| 2024-09-02 | Labor Day | Yes | No |
| 2024-10-14 | Columbus Day | Yes | No |
| 2024-11-05 | Election Day | Yes | No |
| 2024-11-11 | Veterans Day | Yes | No |
| 2024-11-28 | Thanksgiving Day | Yes | No |
| 2024-11-29 | Day after Thanksgiving | No | Yes |
| 2024-12-24 | Christmas Eve | No | Yes |
| 2024-12-25 | Christmas Day | Yes | No |
| 2024-12-31 | New Year's Eve | No | Yes |

The three manually added dates are special-calendar days for continuity with
Stage 1. They must not be described as official New York holidays.

Weather-only inspection found two event/special-day overlaps: snow on
`2024-01-15` and snow on `2024-12-24`. No other primary weather event overlaps
the frozen special-day list. This is descriptive calendar support information,
not a taxi result and not a reason to alter either definition.

## 6. Primary scientific hypotheses

All confirmatory scientific hypotheses are two-sided. No direction is fixed
from preliminary Stage-1 findings.

| Scientific question | Weather term | Formal null hypothesis | Formal alternative hypothesis |
|---|---|---|---|
| RQ1 | `extreme_rain` | `H0,rain: beta_rain = 0` | `HA,rain: beta_rain != 0` |
| RQ2 | `extreme_wind` | `H0,wind: beta_wind = 0` | `HA,wind: beta_wind != 0` |
| RQ3 | `snow_day` | `H0,snow: beta_snow = 0` | `HA,snow: beta_snow != 0` |
| RQ4 | `extreme_heat` | `H0,heat: beta_heat = 0` | `HA,heat: beta_heat != 0` |
| RQ5 | `extreme_cold` | `H0,cold: beta_cold = 0` | `HA,cold: beta_cold != 0` |

The primary nominal alpha is 0.05. Primary coefficient confidence intervals
are 95% HAC intervals. Individual confirmatory significance claims use the
Benjamini-Hochberg adjusted p-values defined in Section 8.

## 7. OLS point estimates and primary HAC inference

Point estimates are ordinary least-squares coefficients. Primary covariance,
standard errors, coefficient tests, confidence intervals, and the joint weather
test use Newey-West heteroskedasticity-and-autocorrelation-consistent covariance
with:

```text
cov_type       = "HAC"
maxlags        = 7
kernel         = "bartlett"
use_correction = True
use_t          = True
```

Lag 7 is primary because daily residual dependence may extend over weekly
horizons and Stage 1 used lag 7. `use_correction=True` requests the supported
finite-sample covariance correction. `use_t=True` freezes Student-t coefficient
inference and robust F-form joint Wald inference rather than leaving the
reference distribution to a package default.

The exact intended call is:

```python
import statsmodels.formula.api as smf

primary_model = smf.ols(PRIMARY_FORMULA, data=analysis_df).fit(
    cov_type="HAC",
    cov_kwds={
        "maxlags": 7,
        "kernel": "bartlett",
        "use_correction": True,
    },
    use_t=True,
)
```

The implementation must assert `primary_model.cov_type == "HAC"`, record the
effective covariance keywords, and verify that the coefficient vector matches
the corresponding ordinary OLS fit. Only the covariance-based quantities may
change.

### Dependency/API gate before inference

The current project `requirements.txt` contains only the acquisition and
validation dependencies and does not yet pin `statsmodels`; the current
project-local `.venv` cannot import it. Therefore, no claim is made that a
project-pinned runtime was executed in this documentation task.

The implementation target is `statsmodels==0.14.6`. Its official stable API
documents `OLS.fit(cov_type, cov_kwds, use_t)` and the HAC keywords `maxlags`,
`kernel`, and `use_correction`. Before any inference, a separately approved
dependency step must add the exact pin, install it in the project-local
environment, and run a synthetic API smoke test confirming the call above and
the robust Wald call below. If installation, import, or any keyword/behavior
check fails, analysis must stop; covariance settings must not be changed
silently.

## 8. Primary multiple-testing family

The primary confirmatory family contains exactly the five raw p-values for
RQ1-RQ5. It excludes:

- the intercept;
- `is_calendar_special_day`;
- month and weekday controls;
- diagnostic tests;
- the omnibus test; and
- all secondary, robustness, and exploratory analyses.

Benjamini-Hochberg FDR correction is applied at `q = 0.05`:

```python
reject, p_bh, _, _ = multipletests(
    primary_weather_raw_pvalues,
    alpha=0.05,
    method="fdr_bh",
)
```

For every primary weather coefficient, the final table reports:

- `beta`;
- HAC standard error;
- raw two-sided p-value;
- BH-adjusted p-value;
- 95% HAC confidence interval;
- `100 * (exp(beta) - 1)`; and
- transformed lower and upper confidence limits.

All 95% HAC confidence intervals reported in this project are pointwise, not
simultaneous and not BH-adjusted. For every BH family, both the raw and
BH-adjusted p-values are reported; formal individual significance decisions use
BH adjustment at `q = 0.05`, while pointwise confidence intervals communicate
coefficient uncertainty and magnitude. If a pointwise interval and the BH
decision appear superficially inconsistent, both are reported transparently and
the family is not reinterpreted from the pointwise interval alone. This rule
applies to the primary, Mann-Whitney, continuous-dose, HAC-sensitivity,
trip-behavior, and exploratory-interaction BH families.

## 9. Primary omnibus weather test

The primary omnibus hypothesis is

```text
H0: beta_rain = beta_wind = beta_snow = beta_heat = beta_cold = 0
HA: at least one of these coefficients differs from zero.
```

The five-row restriction matrix must be constructed from the fitted design
column names, not from assumed column positions. The exact intended call is:

```python
weather_terms = [
    "extreme_rain",
    "extreme_wind",
    "snow_day",
    "extreme_heat",
    "extreme_cold",
]
R = restriction_matrix_from_named_terms(primary_model.params.index, weather_terms)
joint_weather_wald = primary_model.wald_test(R, use_f=True, scalar=True)
```

This is a 5-df robust joint Wald/F test using the same HAC covariance as the
primary model. Report the robust F statistic, numerator and denominator degrees
of freedom, and p-value.

The Stage-1 plain-iid likelihood-ratio/GLRT comparison is not the principal
omnibus test. The main framework explicitly allows heteroskedasticity and serial
dependence through HAC covariance, so the robust Wald test is aligned with the
coefficient inference.

GLRT, MP, and UMP are important course concepts, but they are not forced into
the main observational multivariable city-day analysis when their assumptions
or purpose do not match. A mathematically weaker or misaligned test will not be
added merely to check a course-topic box.

## 10. Unadjusted Stage-1-style demand benchmarks

For continuity, each primary event receives one unadjusted event-versus-
non-event daily-demand comparison. Report:

- event and non-event sample sizes;
- event and non-event means;
- event and non-event medians;
- raw percentage difference in means;
- two-sided Mann-Whitney U statistic;
- rank-biserial effect size;
- raw p-value; and
- BH-adjusted p-value across these five comparisons.

The intended implementation is:

```python
mw = scipy.stats.mannwhitneyu(event_days, non_event_days, alternative="two-sided")
rank_biserial = 2 * mw.statistic / (n_event * n_non_event) - 1
```

With the event group supplied first, positive rank-biserial values mean event
days tend to have higher demand. The raw mean percentage difference is
`100 * (mean_event / mean_non_event - 1)`.

These comparisons are **descriptive/unadjusted benchmarks only**. They do not
control seasonality, weekday, or special-day confounding, and the days may be
temporally dependent. They cannot replace the adjusted HAC result. New Welch,
Levene, or chi-square tests are not added to the final main workflow merely to
increase the number of tests. Exact Stage-1 results may be reproduced only in
the separate decomposition.

## 11. Prespecified continuous-dose secondary demand model

The secondary demand formula is:

```text
log_daily_trips_d = beta_0
                  + beta_prcp * prcp_10mm_d
                  + beta_wind * awnd_ms_d
                  + beta_t1 * tmean_centered_c_d
                  + beta_t2 * tmean_centered_sq_d
                  + beta_snow * snow_day_d
                  + the same calendar controls
                  + error_d
```

Exact formula-interface representation:

```python
CONTINUOUS_FORMULA = (
    "log_daily_trips ~ prcp_10mm + awnd_ms "
    "+ tmean_centered_c + tmean_centered_sq + snow_day "
    "+ C(month, Treatment(reference=1)) "
    "+ C(day_of_week_num, Treatment(reference=0)) "
    "+ is_calendar_special_day"
)
```

This model uses the identical HAC settings from Section 7. `snow_day` remains
the continuous-model snow term; `snow_10mm` is robustness only.

Interpretation:

- `prcp_10mm`: association per 10 mm higher daily precipitation;
- `awnd_ms`: association per 1 m/s higher average wind;
- `tmean_centered_c` and `tmean_centered_sq`: one joint nonlinear temperature
  relationship; and
- `snow_day`: association with measurable-snow occurrence.

### Four-concept secondary family

The secondary family contains exactly four conceptual p-values:

1. precipitation: `H0,prcp: beta_prcp = 0` versus
   `HA,prcp: beta_prcp != 0`;
2. wind: `H0,wind-continuous: beta_wind = 0` versus
   `HA,wind-continuous: beta_wind != 0`;
3. temperature: `H0,temp: beta_t1 = beta_t2 = 0` versus
   `HA,temp: at least one of beta_t1 and beta_t2 differs from zero`, tested by
   a robust 2-df HAC Wald/F test; and
4. snow: `H0,snow-continuous: beta_snow = 0` versus
   `HA,snow-continuous: beta_snow != 0`.

BH correction at `q = 0.05` is applied across these four values. The joint
temperature p-value is the temperature family member. Individual linear and
quadratic temperature coefficients are reported but do not create additional
family members.

## 12. Adjusted temperature-demand curve

The continuous model will produce a prespecified adjusted relative-demand
curve over the observed 2024 `tmean_c` range only. No extrapolation is allowed.

Let `c = tmean_reference_c`. For a grid temperature `x`, define the log-demand
contrast relative to `c`:

```text
delta(x) = beta_t1 * (x - c) + beta_t2 * (x - c)^2
relative demand (%) = 100 * (exp(delta(x)) - 1)
```

Because every other covariate is held identical in the contrast, the additive
calendar and other-weather terms cancel. For a transparent prediction frame,
set precipitation to 0 mm, wind to the weather-only 2024 median, `snow_day` to
0, and marginalize calendar controls over the actual 366-day calendar; these
choices do not change the relative contrast above.

At each grid point, calculate the variance of the named linear contrast from
the model's HAC covariance matrix, form a 95% t-based interval on the log
contrast, and transform both endpoints with `100 * (exp(.) - 1)`. The plot must
show the reference at 0%, the observed temperature range, and the 95% uncertainty
band. The grid, reference, holding values, and contrast formula are fixed before
viewing the curve.

## 13. Complete diagnostic audit

Diagnostics are performed on the primary binary demand model. OLS residuals
and fitted values are identical whether ordinary or HAC covariance is attached.
Diagnostic findings do not automatically remove observations or change the
primary specification.

### 13.1 Multicollinearity and design

- Confirm full column rank and list the treatment-coded design columns.
- Produce the predictor correlation matrix for usable non-intercept columns.
- Calculate VIF for every non-intercept design column using the same complete
  model rows.
- Report the raw design-matrix condition number.
- Also report a scale-standardized non-intercept condition number so unit scale
  is distinguishable from structural collinearity.
- Do not remove a scientifically required variable solely to lower VIF.

### 13.2 Residual shape and functional form

- Residual-versus-fitted plot with a zero reference line and smooth trend.
- Normal QQ plot.
- Residual histogram or density plot.
- Residual skewness and Fisher/excess kurtosis, with definitions stated.
- Jarque-Bera statistic and p-value.
- Omnibus normality statistic and p-value where supported.
- Inspect whether residual trend suggests omitted nonlinearity, but do not alter
  the primary binary specification after seeing the diagnostic.

### 13.3 Heteroskedasticity

- Breusch-Pagan diagnostic using OLS residuals and the complete exogenous design
  matrix, including the intercept.
- Treat the test as diagnostic; HAC remains primary regardless of its result.

### 13.4 Temporal dependence

- Durbin-Watson statistic.
- Residual ACF through lag 28, with `fft=False` for deterministic direct
  calculation.
- Residual PACF through lag 28 using the Yule-Walker MLE method (`method="ywm"`).
- Ljung-Box Q diagnostics at exactly lags 7, 14, and 21 with
  `return_df=True`.
- Interpret these as model diagnostics, not a multiple-testing family.

### 13.5 Influence

Using the ordinary OLS result with the same point estimates and design, report:

- leverage/hat values;
- Cook's distance;
- internally studentized residuals;
- externally studentized residuals where computable; and
- the dates attached to the largest values.

For transparent flags, show leverage above `2p/n`, Cook's distance above
`4/n`, and absolute studentized residual above 3. These are review flags, not
automatic deletion rules. No date may be deleted because it is influential,
raises VIF, or changes significance. Exclusion requires an independently
documented data-quality reason.

## 14. HAC-lag robustness

The same primary OLS coefficient vector is evaluated under HAC lags:

```text
1, 3, 7, 14, 21
```

Every fit uses the Bartlett kernel, `use_correction=True`, and `use_t=True`.
Only covariance-based quantities may change. The implementation must assert
that all coefficient vectors equal the primary OLS vector within numerical
tolerance.

At each lag report the five weather standard errors, confidence intervals, raw
p-values, and BH-adjusted p-values, with BH applied across the five weather
coefficients within that lag. These lag fits are covariance sensitivity checks,
not five new confirmatory families. Lag 7 remains primary regardless of which
lag produces smaller p-values.

## 15. Time-aware block-bootstrap robustness

The bootstrap is a robustness confidence-interval analysis, not the primary
inferential method.

Use a circular moving-block residual bootstrap with:

```text
primary block length = 7 days
sensitivity block length = 14 days
attempted replications per block length = 2,000
RNG = numpy.random.default_rng(20240621)
```

Procedure:

1. Fit the fixed primary OLS design and retain fitted values and centered
   residuals in chronological order.
2. For each replication, sample circular residual-block starting positions
   uniformly, concatenate complete blocks with wraparound, and truncate to 366
   residuals.
3. Construct `y_star = fitted + resampled_residuals`.
4. Refit OLS using the fixed preconstructed 366-row design matrix. This keeps
   every categorical design column present and prevents bootstrap category
   disappearance.
5. Store the five weather coefficients for successful fits and form percentile
   95% intervals.

Every attempted draw must be counted. Report successful fits, failed fits,
failure reasons, and any numerical-rank warning. Failed draws are not silently
replaced or discarded. If fewer than 1,900 of 2,000 draws succeed, the bootstrap
result is considered unstable and must be diagnosed rather than interpreted as
clean robustness evidence.

## 16. Frozen weather-composite and threshold robustness

### 16.1 Median-composite model

Refit the primary binary demand model with:

```text
median_extreme_rain
median_extreme_wind
median_snow_day
median_extreme_heat
median_extreme_cold
```

All other choices remain identical: outcome, calendar controls, HAC lag 7,
kernel, correction, t reference, five-hypothesis BH family, and reporting. The
mean-composite model remains primary regardless of significance.

### 16.2 Threshold grid

For one weather type at a time, replace only that event indicator while leaving
the other four at their primary definitions:

| Concept | Less extreme | Primary | More extreme |
|---|---|---|---|
| Rain | `rain_q90` | `rain_q95` | `rain_q975` |
| Wind | `wind_q90` | `wind_q95` | `wind_q975` |
| Heat | `heat_q90` | `heat_q95` | `heat_q975` |
| Cold | `cold_q10` | `cold_q05` | `cold_q025` |
| Snow | - | `snow_day` | - |

The current weather-only support labels remain frozen. Mean-composite Q97.5
rain and wind have six events and are `sparse_low_power`; Q97.5 heat has nine
and is `sparse_low_power`; Q05 cold has nine and is `sparse_low_power`; Q02.5
cold has two and is `descriptive_only`. No threshold is selected by significance.

Sensitivity models do not create a new confirmatory p-value family. Emphasize
direction, magnitude, confidence-interval width, and stability as the threshold
changes.

## 17. Weekend interactions

Define:

```text
is_weekend = 1 for Saturday or Sunday; 0 otherwise.
```

Five separate exploratory models are prespecified. Each includes all five
primary weather main effects, all primary calendar controls, and exactly one
`weather_event:is_weekend` term. It does not add a separate `is_weekend` main
effect because the complete weekday controls already span it.

For example, the rain extension is:

```python
RAIN_WEEKEND_FORMULA = PRIMARY_FORMULA + " + extreme_rain:is_weekend"
```

The same pattern is used separately for wind, snow, heat, and cold. The five
interaction p-values form one exploratory BH family at `q=0.05`.

Weather/calendar-only event-count eligibility values, frozen before taxi
inference, are:

| Interaction | Total event days | Weekend event days | Weekday event days | Eligibility classification |
|---|---:|---:|---:|---|
| Rain x weekend | 10 | 5 | 5 | `ELIGIBLE_FOR_EXPLORATORY_INFERENCE` |
| Wind x weekend | 16 | 4 | 12 | `SPARSE` |
| Snow x weekend | 9 | 3 | 6 | `SPARSE` |
| Heat x weekend | 18 | 4 | 14 | `SPARSE` |
| Cold x weekend | 9 | 5 | 4 | `SPARSE` |

The eligibility rule is fixed: if either event stratum has fewer than five event
days, the interaction is `SPARSE` and cannot support a strong inferential claim.
Rain satisfies this minimum event-count gate and is therefore
`ELIGIBLE_FOR_EXPLORATORY_INFERENCE`; that label does not mean supported,
significant, robust, or established. Rain still has only 10 total event days, so
its interaction estimate and pointwise interval require cautious exploratory
interpretation. Sparse estimates are preserved when estimable but cannot be
promoted from nominal significance.

Weather-by-special-day interactions are excluded from the planned hierarchy.
Rare event counts and only 17 special-calendar days would create sparse cells
and unstable estimates. `is_calendar_special_day` remains a primary main
control.

## 18. Secondary trip-behavior models

The four primary behavior outcomes and modeled scales are:

| Outcome | Modeled response | Scale interpretation |
|---|---|---|
| `avg_duration_min` | `log_avg_duration = ln(avg_duration_min)` | exact percent association |
| `avg_trip_distance` | `log_avg_distance = ln(avg_trip_distance)` | exact percent association |
| `avg_total_amount` | `log_avg_total_amount = ln(avg_total_amount)` | exact percent association |
| `tip_pct_card_ratio` | unchanged raw percentage | percentage-point association |

Natural log, not `log1p`, is used for the first three because the validated
daily outcomes are strictly positive. The approved tip ratio is not logged.
The deprecated arithmetic mean of trip-level tip percentages remains diagnostic
only and is not modeled as a primary behavior outcome.

Each behavior model uses:

- the five primary mean-composite binary weather indicators;
- January-reference month fixed effects;
- Monday-reference weekday fixed effects;
- `is_calendar_special_day`;
- OLS point estimates; and
- primary HAC lag 7 with the settings in Section 7.

Each city-day receives equal model weight. Days are not weighted by contributing
trip counts.

The 4 outcomes by 5 weather coefficients define one secondary family of 20
raw p-values. Apply one BH correction across all 20 at `q=0.05`. Calendar and
intercept p-values are excluded. Report coefficient, HAC standard error, 95%
CI, raw p-value, BH p-value, and the scale-appropriate transformed association.

Robustness outcomes are:

```text
median_duration_min
median_trip_distance
median_total_amount
median_tip_pct_card
```

The first three robustness responses are modeled on the natural-log scale when
strict positivity is confirmed; median tip percentage remains on its raw
percentage-point scale. Median outcomes do not replace mean/ratio outcomes
based on significance.

## 19. Stage-1-to-final decomposition

Three explicitly labeled analyses explain why final results may differ from the
presentation without falsely attributing every change to one component.

### A. Exact Stage-1 benchmark

- Original Stage-1 strict taxi daily dataset.
- Original Central Park Stage-1 weather definitions.
- Original Stage-1 model structure: log daily trips, five weather flags,
  calendar month, weekday, and original Stage-1 holiday indicator, with HAC lag
  7 as coded.
- Preserve original naming and implementation details needed to reproduce the
  presentation, including its original six-term weather-plus-holiday BH table
  if reproducing that exact table.

Purpose: reproduce the presentation, including known limitations. This is not
the final inferential analysis.

### B. Taxi-layer update

- Final validated taxi daily outcomes replace the original strict taxi daily
  dataset; this is the only component changed from analysis A.
- Original Central Park Stage-1 weather definitions are retained unchanged.
- Original Stage-1 regression formula, calendar controls, holiday indicator,
  and HAC lag 7 implementation are retained unchanged.

Purpose: quantify the taxi-layer update while weather exposure, regression
specification, calendar controls, and HAC settings are held fixed. A difference
may be attributed to the taxi-data layer only under this change-one-component
comparison.

### C. Weather-exposure update / final model

- Final validated taxi daily outcomes are retained from analysis B.
- Final frozen multi-station weather exposure replaces the original Central
  Park Stage-1 weather definitions.
- Final prespecified regression, calendar controls, HAC implementation, and
  corrected scientific BH families in this document are used.

Purpose: quantify the additional change from the final weather-exposure and
analysis design and provide the final scientific result. Point-estimate changes
must be reported separately from changes in inferential reporting or
multiplicity correction. No difference is attributed to a particular component
unless that component is isolated while the others are held fixed.

Differences are described as associated with a design step only when the
comparison truly holds the other relevant components fixed. This decomposition
is a robustness and communication device, not a significance-selection device.

## 20. Count-model policy

The Stage-1 Negative Binomial model is excluded from the primary inferential
hierarchy because its temporal covariance treatment was not aligned with the
HAC primary analysis. Demand being a count does not by itself require a count
model after daily aggregation and log transformation.

A count-model robustness analysis may be considered only after its temporal
covariance treatment, convergence, and scientific value are explicitly
validated. It can never override the frozen primary log-OLS result. No count
model is run in this specification stage.

## 21. Model fit and reporting

For every OLS model, report `R2` and adjusted `R2`. Adjusted R-squared is
especially important when models contain different numbers of predictors.
Neither R-squared measure determines which scientifically prespecified model is
primary. A larger fit statistic cannot promote a robustness or exploratory
model.

Tables distinguish:

- point estimates from covariance assumptions;
- raw from multiplicity-adjusted p-values;
- confirmatory from secondary, robustness, and exploratory results; and
- percentage changes from percentage-point changes.

## 22. Association language and limitations

Use:

- "adjusted association"; or
- "association after controlling for calendar factors."

Do not use "causal effect." Potential residual confounding includes:

- seasonality not fully represented by month fixed effects;
- taxi supply;
- transit disruptions;
- special events not captured by the frozen calendar indicator;
- reporting patterns; and
- spatial approximation of citywide weather by the fixed station composite.

## 23. Frozen results hierarchy

### Tier 1 - Confirmatory

Primary binary demand model, five weather hypotheses with BH correction, and
one robust joint weather Wald test.

### Tier 2 - Prespecified secondary

Continuous-dose demand model and its four-concept BH family, including the
joint nonlinear temperature test.

### Tier 3 - Secondary outcomes

Duration, distance, total amount, and final card-tip ratio models, with one
20-hypothesis BH family.

### Tier 4 - Robustness

Median weather composite, threshold grid, HAC-lag sensitivity, block bootstrap,
behavior medians, and Stage-1 decomposition.

### Tier 5 - Exploratory

Five separate weather-by-weekend interaction models and their separate
five-test BH family.

No lower-tier result may be promoted because it has a smaller p-value.

## 24. Intended final-paper narrative

The final article is organized around this scientific sequence:

1. Stage 1 suggested that raw and calendar-adjusted patterns can differ.
2. Final validation corrected taxi aggregation and the card-tip estimand.
3. A fixed multi-station design addressed the single-Central-Park limitation.
4. The primary question is whether historically defined extreme-weather days
   are associated with citywide taxi demand after calendar adjustment.
5. Continuous weather assesses dependence on exposure dichotomization and
   allows a nonlinear temperature relationship.
6. Robustness analyses assess alternative spatial aggregation, thresholds,
   covariance lags, and time-aware resampling.
7. Secondary outcomes assess whether weather is associated only with trip
   volume or also with trip characteristics.

The paper will not be reorganized around whichever p-values are smallest.

## 25. Final-paper visual strategy

Given the eight-page limit, target a small set of high-value visuals:

1. one concise data/exposure or time-series figure;
2. one primary adjusted weather-coefficient forest plot;
3. one continuous-weather/nonlinear temperature figure if scientifically
   informative; and
4. at most one compact robustness or behavior figure.

Exact figure selection occurs only after results are frozen. Each final figure
must have an informative title, explicit axis labels and units, readable fonts,
a colorblind-friendly palette, clear legend where needed, concise caption,
unclipped elements, and terminology consistent with the paper. Diagnostic
figures are not automatically final-paper figures.

## 26. No outcome-driven amendments

After approval, the following cannot change in response to coefficients,
confidence intervals, or p-values:

- the primary outcome and natural-log transformation;
- the five-event primary model;
- month, weekday, and special-day controls;
- HAC lag 7, Bartlett kernel, finite-sample correction, and t/F inference;
- the five-member primary BH family;
- the continuous secondary model and four-concept family;
- behavior outcome scales and the 20-member family;
- the interaction support rule; and
- the tiered robustness hierarchy.

Any genuinely necessary amendment must be documented explicitly before the
affected result is interpreted.

## 27. Reproducibility and implementation gates

Before final inference, implementation must:

1. pin and validate the specified `statsmodels` runtime as described in
   Section 7;
2. build calendar fields from the explicit date list in Section 5;
3. validate 366 unique joined dates without examining associations;
4. verify all frozen source hashes;
5. record exact formulas, design-column names, reference levels, covariance
   arguments, package versions, RNG seed, and test-family membership;
6. separate model-building outputs from diagnostic and final-paper artifacts;
7. test exact BH-family extraction so control coefficients cannot enter by
   accident; and
8. prevent analysis code from selecting thresholds, covariance lags, or models
   according to significance.

## 28. Immutability confirmation

Creating this document does not alter:

- final taxi processed data;
- final weather processed data;
- raw taxi or NOAA inputs;
- the original notebook;
- the final cleaning specification;
- the final tip-estimand decision;
- the final weather-design specification;
- the final weather-variable specification; or
- any previously committed validation report.

No taxi-weather inference, model coefficient, confidence interval, or p-value
is produced by this specification.
