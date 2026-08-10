# Processed-data dictionary

This dictionary covers the fields needed to understand and reproduce the final analysis. Names match the frozen CSV headers exactly.

## Shared identifier

| Field | Definition |
|---|---|
| `date` | Calendar date. The final inference joins taxi and weather data one-to-one on this field for all 366 dates in 2024. |

## Primary taxi outcomes

Source: `data/processed/taxi_daily_primary_2024.csv`.

| Field | Definition |
|---|---|
| `daily_trips` | Count of validated completed Yellow Taxi trips assigned to the pickup date under the prespecified primary cleaning rules. This measures realized taxi activity, not pure latent passenger demand. |
| `avg_duration_min` | Arithmetic mean trip duration in minutes among duration-eligible trips on the date. |
| `n_duration_eligible` | Number of trips contributing to `avg_duration_min`. |
| `median_duration_min` | Median trip duration in minutes among duration-eligible trips. |
| `avg_trip_distance` | Arithmetic mean trip distance in miles among distance-eligible trips on the date. |
| `n_distance_eligible` | Number of trips contributing to `avg_trip_distance`. |
| `median_trip_distance` | Median trip distance in miles among distance-eligible trips. |
| `avg_total_amount` | Arithmetic mean `total_amount` in US dollars among total-amount-eligible trips on the date. |
| `n_total_amount_eligible` | Number of trips contributing to `avg_total_amount`. |
| `median_total_amount` | Median eligible total charge in US dollars. |
| `tip_pct_card_ratio` | Primary aggregate card-tip outcome: 100 × the sum of eligible card-trip tip amounts divided by the sum of eligible card-trip fare amounts for the date. This is a ratio of daily aggregates, expressed in percentage points. |
| `sum_card_tip_amount` | Numerator-eligible daily sum of card-trip tip amounts in US dollars used in `tip_pct_card_ratio`. |
| `sum_card_fare_amount` | Daily sum of eligible card-trip fare amounts in US dollars; denominator of `tip_pct_card_ratio`. |
| `median_tip_pct_card` | Robustness outcome: median trip-level card-tip percentage among eligible card trips. |
| `avg_tip_pct_card_diagnostic` | Arithmetic mean of eligible trip-level card-tip percentages. It is diagnostic only and is not an inferential outcome. |

Columns whose names contain `sensitivity`, `candidate`, `signed`, `all_positive`, or alternative thresholds preserve prespecified diagnostics and robustness variants. They do not replace the primary fields above.

## Stage-1 reproduction outcome

Source: `data/processed/taxi_daily_stage1_strict_2024.csv`.

| Field | Definition |
|---|---|
| `daily_trips_stage1_strict` | Daily completed-trip count after the strict Stage-1 reproduction filters; retained for decomposition and provenance, not as the final primary outcome. |

## Final weather exposures

Source: `data/processed/weather_daily_final_2024.csv`. Unless a field says `median` or `sensitivity`, the primary non-wind weather composite is the equally weighted arithmetic mean across Central Park, LaGuardia, Newark, and JFK, requiring all four stations. Primary AWND is the mean across LaGuardia, Newark, and JFK, requiring all three airports.

| Field | Unit / values | Definition |
|---|---|---|
| `prcp_mm` | mm | Strict primary daily precipitation arithmetic-mean composite. |
| `awnd_ms` | m/s | Strict primary daily average-wind-speed arithmetic-mean composite. |
| `tmax_c` | °C | Strict primary daily maximum-temperature arithmetic-mean composite. |
| `tmin_c` | °C | Strict primary daily minimum-temperature arithmetic-mean composite. |
| `snow_mm` | mm | Strict primary daily snowfall arithmetic-mean composite. |
| `prcp_10mm` | 10 mm | `prcp_mm / 10`, used in the secondary continuous-dose model. |
| `snow_10mm` | 10 mm | `snow_mm / 10`, used in robustness analysis. |
| `tmean_c` | °C | `(tmax_c + tmin_c) / 2` after station aggregation. |
| `tmean_centered_c` | °C | `tmean_c` centered at the frozen historical reference mean. |
| `tmean_centered_sq` | °C² | Square of `tmean_centered_c`, allowing a prespecified nonlinear continuous-temperature relationship. |
| `extreme_rain` | 0/1 | 1 when `prcp_mm` is at least the 2015–2023 wet-day 95th percentile; otherwise 0. Quantiles use NumPy's linear method. |
| `extreme_wind` | 0/1 | 1 when strict `awnd_ms` is at least its valid 2015–2023 95th percentile; otherwise 0. |
| `snow_day` | 0/1 | 1 when `snow_mm > 0`; otherwise 0. This is a measurable-snow indicator, not a percentile event. |
| `extreme_heat` | 0/1 | 1 when `tmax_c` is at least its 2015–2023 95th percentile; otherwise 0. |
| `extreme_cold` | 0/1 | 1 when `tmin_c` is at or below its 2015–2023 5th percentile; otherwise 0. |
| `n_stations_prcp`, `n_stations_tmax`, `n_stations_tmin`, `n_stations_snow` | count | Number of stations contributing to each non-wind composite. |
| `n_stations_awnd` | count | Number of eligible airport stations contributing to strict AWND. |

Fields beginning with `median_` are the median-composite robustness exposures or their independently derived indicators. Event fields ending in alternate quantiles (`q90`, `q975`, `q10`, or `q025`) implement the prespecified threshold-sensitivity grid. `awnd_mean_min2_sensitivity` and `n_stations_awnd_min2` are the at-least-two-airport wind sensitivity series, not the primary exposure.

## Historical weather fields

Source: `data/processed/weather_historical_primary_2015_2023.csv`.

This file contains the same continuous composite, station-count, trace, scaling, and temperature fields for the 3,287 historical dates used to establish thresholds. It does not contain the final 2024 binary event columns because those indicators are produced by applying the frozen historical thresholds to 2024.

## Calendar controls created at analysis time

Calendar controls are deterministic functions of `date` and therefore are not stored in the processed CSVs.

| Analysis field | Definition |
|---|---|
| `month` | Integer calendar month, 1–12; modeled categorically with January as the reference. |
| `day_of_week_num` | Integer day of week using pandas convention: Monday = 0 through Sunday = 6; modeled categorically with Monday as the reference. |
| `is_calendar_special_day` | Indicator for the 17 prespecified 2024 federal, local, election, and adjacent holiday/special dates frozen in `run_final_statistical_analysis.py`. |
| `is_weekend` | Indicator for Saturday or Sunday; used only in prespecified exploratory weekend-interaction analysis because weekday fixed effects are already in the primary model. |
| `log_daily_trips` | Natural logarithm of `daily_trips`, created after the validated one-to-one daily join and used as the primary regression outcome. |
