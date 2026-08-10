# Final Weather Variable and Extreme-Event Specification

## Status and purpose

This document prespecifies the final weather variables and conceptual extreme-event definitions before threshold calculation, taxi-weather integration, or inference. It is the source of truth for the next weather-processing stage and is subordinate to the frozen station and aggregation design in `docs/final_weather_design_specification.md`.

This checkpoint is documentation only. It does not calculate a numeric threshold, inspect 2024 event counts, construct an event indicator, join taxi and weather data, fit a model, or calculate a p-value.

## Frozen exposure source

The approved weather-design commit is `7b78a126bb52f72248397782fcc382f63fc41c7c`.

The fixed exposure design is:

| Variable | Primary station membership | Primary aggregation | Robustness aggregation |
|---|---|---|---|
| PRCP | Central Park, LaGuardia, Newark, JFK | Equally weighted arithmetic mean | Median |
| TMAX | Central Park, LaGuardia, Newark, JFK | Equally weighted arithmetic mean | Median |
| TMIN | Central Park, LaGuardia, Newark, JFK | Equally weighted arithmetic mean | Median |
| SNOW | Central Park, LaGuardia, Newark, JFK | Equally weighted arithmetic mean | Median |
| AWND | LaGuardia, Newark, JFK | Strict equally weighted arithmetic mean requiring all three | Median of all three |

The historical reference period is `2015-01-01` through `2023-12-31`. The analysis year is `2024-01-01` through `2024-12-31`. The 2024 analysis year must not influence historical threshold estimation or the historical temperature-centering constant.

## Primary confirmatory binary weather variables

The following five variables form the primary confirmatory binary weather representation.

### Extreme rain

Name: `extreme_rain`

Let `prcp_mm` denote the strict primary PRCP arithmetic-mean composite. Define the historical rain reference sample as historical dates for which `prcp_mm > 0` mm. The extreme-rain threshold is the 95th percentile of `prcp_mm` within that historical wet-day sample.

For an analysis date `d`:

`extreme_rain_d = 1(prcp_mm_d >= historical wet-day PRCP Q95)`

Otherwise it is zero when the strict primary PRCP exposure is observed. The wet-day conditioning preserves the Stage-1 concept that upper-tail rain intensity should be defined among measurable-rain days rather than by the mass of zero-rain dates. The threshold must use 2015–2023 only.

### Extreme wind

Name: `extreme_wind`

Let `awnd_ms` denote the strict three-airport AWND arithmetic-mean composite. Its primary threshold is the 95th percentile among all valid strict historical AWND dates from 2015–2023.

`extreme_wind_d = 1(awnd_ms_d >= historical strict AWND Q95)`

The two historical dates lacking all three airports remain excluded from the primary quantile sample. The at-least-two-airport sensitivity series must not define the primary cutoff.

### Extreme heat

Name: `extreme_heat`

Let `tmax_c` denote the strict primary TMAX arithmetic-mean composite.

`extreme_heat_d = 1(tmax_c_d >= historical TMAX Q95)`

The reference sample contains all strict historical TMAX dates from 2015–2023.

### Extreme cold

Name: `extreme_cold`

Let `tmin_c` denote the strict primary TMIN arithmetic-mean composite.

`extreme_cold_d = 1(tmin_c_d <= historical TMIN Q05)`

The reference sample contains all strict historical TMIN dates from 2015–2023.

### Snow day

Name: `snow_day`

Let `snow_mm` denote the strict primary SNOW arithmetic-mean composite.

`snow_day_d = 1(snow_mm_d > 0 mm)`

This is a measurable-snow occurrence indicator, not a 95th-percentile extreme indicator. Measurable snow is rare in New York City, and Stage 1 represented snow as occurrence rather than a percentile tail.

## Event overlap

The five indicators are not mutually exclusive. No priority or mutually exclusive category rule is permitted. A date may satisfy multiple event definitions where physically possible.

The later analysis must report an event-overlap table or matrix before interpreting models containing these indicators.

## Exact quantile convention

Every percentile threshold in this specification will use the standard linear empirical quantile convention implemented as:

```python
numpy.quantile(values, q, method="linear")
```

An implementation is acceptable only if it is exactly equivalent to this convention.

Upper-tail indicators use `>= threshold`. The lower-tail cold indicator uses `<= threshold`. The interpolation method must not be changed later to alter the number of 2024 event days.

## Primary continuous weather variables

The following continuous-dose variables are prespecified as a complementary secondary analysis:

| Name | Definition | Unit |
|---|---|---|
| `prcp_mm` | Strict primary PRCP arithmetic-mean composite | millimeters |
| `prcp_10mm` | `prcp_mm / 10` | 10 millimeters |
| `awnd_ms` | Strict primary AWND arithmetic-mean composite | meters per second |
| `tmean_c` | `(tmax_c + tmin_c) / 2` after station aggregation | degrees Celsius |
| `snow_mm` | Strict primary SNOW arithmetic-mean composite | millimeters |
| `snow_10mm` | `snow_mm / 10` | 10 millimeters |

Binary events remain the primary confirmatory weather representation because the research question concerns extreme weather, the definitions are historically determined, and this preserves continuity with Stage 1. The continuous-dose analysis is prespecified—not post hoc—and will assess sensitivity to dichotomization and characterize dose-response structure.

Continuous snow amount is secondary/robustness because snow is sparse and strongly zero-inflated. It must not replace `snow_day` merely because it later yields a smaller p-value.

## Temperature centering and nonlinearity

Define the fixed historical temperature reference as:

`tmean_reference_c = mean(tmean_c over valid strict dates in 2015–2023)`

Then define:

```text
tmean_centered_c = tmean_c - tmean_reference_c
tmean_centered_sq = tmean_centered_c ^ 2
```

The reference must be estimated only from 2015–2023. The 2024 mean must not be used for centering.

The planned main continuous temperature representation is `tmean_centered_c + tmean_centered_sq`. This allows a non-monotonic temperature-demand association while avoiding the blind inclusion of highly correlated raw TMAX and TMIN predictors in the same continuous model. No model is fitted at this checkpoint.

## Median-composite robustness exposures

The frozen median-station robustness analysis must construct its own historical reference series from the same variable-specific station membership. A numeric threshold estimated from the mean composite must not be applied to the median composite.

The median-composite conceptual definitions are:

- rain: median-composite wet-day Q95, applied with `>=`;
- wind: median-composite AWND Q95, applied with `>=`;
- heat: median-composite TMAX Q95, applied with `>=`;
- cold: median-composite TMIN Q05, applied with `<=`; and
- snow: median-composite SNOW `> 0` mm.

This robustness analysis changes exposure construction while preserving the scientific event concept.

## Threshold-sensitivity grid

Threshold sensitivities are robustness analyses only.

| Weather concept | Sensitivity grid | Primary definition |
|---|---|---|
| Rain among historical wet days | Q90, Q95, Q97.5 | Q95 |
| Wind | Q90, Q95, Q97.5 | Q95 |
| Heat | Q90, Q95, Q97.5 | Q95 |
| Cold | Q10, Q05, Q02.5 | Q05 |
| Snow | SNOW `> 0` only | SNOW `> 0` |

No percentile sensitivity is specified for snow. The sensitivity percentile producing the most favorable significance result must not be selected.

## Low-event-count rule

The primary event definitions do not change in response to 2024 event counts.

For any sensitivity binary definition producing fewer than five event days in 2024:

- report its event count;
- retain the descriptive indicator when useful;
- do not treat its regression coefficient as reliable inferential evidence; and
- do not loosen its threshold merely to increase sample size or significance.

For a sensitivity definition producing five through nine event days:

- inference may be reported;
- explicitly label it as sparse-event, low-power evidence; and
- emphasize confidence intervals rather than binary statistical significance.

## Stage-1 replication role

A separate Stage-1 weather replication will retain the Central Park single-station exposure and validated historical threshold logic for reproducibility and comparison with the presentation. It is not the final primary weather exposure.

The replication will help explain why final estimates may differ after improving station eligibility and spatial representation. Exact Stage-1 threshold values must come from the validated original notebook or prior validated Stage-1 calculation, never from memory.

## Required derived weather variables and metadata

The eventual derived weather dataset must preserve at least:

- `date`;
- primary mean composites: `prcp_mm`, `awnd_ms`, `tmax_c`, `tmin_c`, `snow_mm`;
- continuous scaling: `prcp_10mm`, `snow_10mm`;
- temperature terms: `tmean_c`, `tmean_centered_c`, `tmean_centered_sq`;
- primary events: `extreme_rain`, `extreme_wind`, `extreme_heat`, `extreme_cold`, `snow_day`;
- station counts: `n_stations_prcp`, `n_stations_awnd`, `n_stations_tmax`, `n_stations_tmin`, `n_stations_snow`;
- robustness median composites and their independently estimated event indicators;
- threshold-sensitivity indicators; and
- trace diagnostics for PRCP and SNOW where relevant.

When thresholds are implemented in the next stage, a deterministic metadata/report file must record, for each definition:

- variable;
- historical period;
- eligible historical observation count;
- percentile definition;
- quantile method;
- numeric threshold;
- units;
- composite method;
- station membership;
- number of 2024 event days; and
- exact 2024 event dates.

No such values are calculated in this documentation checkpoint.

## Multicollinearity and model-safety rules

TMAX and TMIN are expected to be strongly correlated. The planned continuous main specification therefore does not blindly place raw TMAX and raw TMIN together. It uses `tmean_centered_c` and `tmean_centered_sq`.

Later model diagnostics must include:

- a predictor correlation matrix;
- variance inflation factors;
- condition diagnostics where useful; and
- explicit assessment of nonlinear-term scaling and interpretation.

No variable will be removed solely because its p-value is nonsignificant.

## Multiple-testing boundary

The five primary binary weather hypotheses form a natural confirmatory scientific family. Control-variable coefficients must not be mixed into that scientific family merely for convenience.

The exact multiple-testing correction and inferential hierarchy will be frozen in the subsequent statistical-model specification before final inference. No raw or corrected p-value is calculated here.

## Interpretation: association, not causation

Weather variables are externally occurring exposures, but this observational city-day analysis estimates adjusted associations, not causal effects.

Potential residual confounding includes:

- seasonality;
- holidays;
- service supply;
- transit disruptions;
- reporting patterns; and
- spatial exposure approximation.

## No outcome-driven changes

After approval of this specification, the following must not change in response to taxi coefficients, p-values, confidence intervals, statistical significance, or a preferred narrative:

- primary Q95/Q05 definitions;
- wet-day conditioning for rain;
- the SNOW `> 0` definition;
- continuous-variable transformations;
- the centered quadratic temperature representation; or
- the threshold-sensitivity percentile grid.

Any later methodological change requires explicit documentation before examining the affected taxi-model result.

## Immutability and deferred work

Creating this specification does not modify raw NOAA data, the frozen weather-design specification, weather-characterization reports, taxi data, taxi pipeline code or outputs, frozen taxi specifications, or the original notebook.

This document does not calculate numeric thresholds, count 2024 events, construct final weather indicators, join taxi data, fit an inferential model, or calculate p-values. Those actions remain deferred to later approved stages.
