# Final Prespecified Statistical Analysis Summary

This is an analysis summary, not the final paper. Results are ordered by the frozen hierarchy and use association language, not causal language.

## Validation

- One-to-one taxi-weather join: 366 city-days, 2024-01-01 through 2024-12-31.
- Duplicate joined dates: 0; unmatched taxi dates: 0; unmatched weather dates: 0.
- Primary weather event counts: {'extreme_rain': 10, 'extreme_wind': 16, 'snow_day': 9, 'extreme_heat': 18, 'extreme_cold': 9}.
- Cold and snow remain `sparse_low_power`.

## CONFIRMATORY: primary binary demand model

| term | association | association_ci_low | association_ci_high | raw_p | bh_adjusted_p | bh_significant_q05 |
|---|---|---|---|---|---|---|
| extreme_rain | 7.128 | 2.088 | 12.42 | 0.005231 | 0.01308 | True |
| extreme_wind | 6.165 | 2.211 | 10.27 | 0.002093 | 0.01047 | True |
| snow_day | -4.481 | -17.13 | 10.1 | 0.526 | 0.526 | False |
| extreme_heat | 7.798 | 1.089 | 14.95 | 0.02214 | 0.03689 | True |
| extreme_cold | 2.606 | -4.078 | 9.757 | 0.453 | 0.526 | False |

The association column is the exact percent association, `100 * (exp(beta) - 1)`. Confidence intervals are pointwise HAC intervals; formal individual significance uses the five-member BH family. The robust joint HAC Wald test gives F=4.95859, df=(5, 342), p=0.000213337. Model R²=0.629024; adjusted R²=0.604075.

## UNADJUSTED DESCRIPTIVE BENCHMARK

| weather_term | event_n | raw_percent_difference_in_means | rank_biserial | raw_p | bh_adjusted_p |
|---|---|---|---|---|---|
| extreme_rain | 10 | 7.673 | 0.2472 | 0.1829 | 0.2286 |
| extreme_wind | 16 | 7.896 | 0.2361 | 0.1105 | 0.1893 |
| snow_day | 9 | -12.45 | -0.3825 | 0.05015 | 0.1893 |
| extreme_heat | 18 | -1.033 | -0.03927 | 0.7796 | 0.7796 |
| extreme_cold | 9 | -7.882 | -0.3091 | 0.1136 | 0.1893 |

These event/non-event comparisons are unadjusted and do not replace the confirmatory calendar-adjusted HAC model.

## PRESPECIFIED SECONDARY

Continuous-dose four-concept BH family:

| concept | raw_p | bh_adjusted_p | bh_significant_q05 |
|---|---|---|---|
| precipitation | 0.1246 | 0.2491 | False |
| wind | 0.0461 | 0.1844 | False |
| temperature_joint_2df | 0.9505 | 0.9505 | False |
| snow | 0.4624 | 0.6165 | False |

The four behavior models produced exactly 20 weather-outcome tests; 4 are BH-significant at q=0.05. Results remain secondary regardless of significance.

## ROBUSTNESS

- HAC lags, median weather composites, and the frozen threshold grid were all run without selecting a preferred result by significance.
- Circular moving-block residual bootstrap: block 7: 2000/2000 successful, block 14: 2000/2000 successful.
- Primary inference remains HAC/Newey-West. The circular moving-block residual bootstrap is a prespecified robustness/sensitivity analysis only; it is not the primary heteroskedasticity-robust inferential procedure.
- Median behavior outcomes available: ['median_duration_min', 'median_trip_distance', 'median_total_amount', 'median_tip_pct_card']; unavailable: [].
- Exact Stage-1 presentation benchmark reproduced: True.
- Stage-1 B -> C beta changes isolate weather-exposure measurement changes because the point-estimate outcome, intercept, calendar controls, special-day control, rows, and design dimensions are identical. Changes in p-values, confidence intervals, or significance do not isolate weather alone because HAC correction, the reference distribution, and the BH family also change.

Primary-result robustness guard: rain is BH-significant across HAC lags and median exposure, although its 7-day block-bootstrap interval narrowly crosses zero. Wind is the most consistently robust primary result. Heat is primary BH-significant but less robust to median exposure and block-bootstrap sensitivity. Snow and cold remain sparse/low-power and are not significant in the primary demand model. No continuous-weather conceptual result is BH-significant. Behavior findings remain secondary.

## EXPLORATORY: weekend interactions

| weather_term | classification | association | raw_p | bh_adjusted_p |
|---|---|---|---|---|
| extreme_rain | ELIGIBLE_FOR_EXPLORATORY_INFERENCE | -5.623 | 0.1785 | 0.4461 |
| extreme_wind | SPARSE | -0.2453 | 0.9352 | 0.9352 |
| snow_day | SPARSE | 4.441 | 0.5972 | 0.7932 |
| extreme_heat | SPARSE | -11.03 | 0.02605 | 0.1302 |
| extreme_cold | SPARSE | 2.548 | 0.6346 | 0.7932 |

Rain × Weekend is only `ELIGIBLE_FOR_EXPLORATORY_INFERENCE`; all other interactions are `SPARSE`. None is promoted into the confirmatory hierarchy.

## Diagnostics and limitations

- Residual skewness: -1.31724; excess kurtosis: 4.83513.
- Breusch-Pagan p=4.2128e-10; Durbin-Watson=0.769217.
- Influence flags identify dates for descriptive review only; no observations were removed.
- Sparse event counts, residual dependence, heteroskedasticity, non-normal residual shape, remaining calendar/event confounding, taxi supply, transit disruption, special events, and spatial approximation limit interpretation.
- Every estimate is an adjusted or unadjusted association, not a causal effect.
