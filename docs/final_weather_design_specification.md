# Final Weather Exposure Design Specification

## Status and purpose

This document is the source of truth for constructing weather exposures in the final NYC Yellow Taxi project. It freezes the weather-station membership, station aggregation, availability rules, derived units, and quality/trace handling before any taxi-weather analysis.

This checkpoint specifies the design only. It does not implement a composite, calculate an extreme-weather threshold, create an event indicator, join taxi and weather data, or run an inferential analysis.

## Evidence and outcome-independent decision

The design was chosen after, and solely from, weather-data eligibility and weather-only station-characterization evidence.

- Station eligibility commit: `bd626bf967729dffaad8a5dcb186244e47d57e2f`
- Shortlist characterization commit: `0ba02aad4bca65bb8c52b8b87ea6ae23c79c883a`

Frozen evidence hashes:

| Evidence artifact | SHA-256 |
|---|---|
| Candidate inventory CSV | `451F614A119B898EE5E9DB1FEE395CD2B034347252ADAEDF5E0A839BD1DCDBEE` |
| Candidate inventory JSON | `D456BBC8F4C3D3FB612DFEA55C64BDAC3D7916F210A5B03C4719E7A5E5AABA7C` |
| Weather characterization JSON | `D90830E83CE8CE951B209705E1D7C042D5F59DF4E2822B4E46ADDAE41E95CA85` |
| Pairwise agreement CSV | `3F31BCB1A58CB6C80D91955DB534DF7A40492A94ECA6A63A97ABA793345683D2` |
| Composite comparison CSV | `F1F7639D1027DEA0FC1BEC93388C6A59623973D76AA09C03BAE0AFBC2E1D7CE9` |

No taxi outcome, taxi-weather association, regression coefficient, confidence interval, p-value, or statistical-significance result was used to choose this weather design.

## Frozen design choice

The final design is **Design 2: a variable-specific, fixed, multi-station citywide exposure**.

Station membership is fixed as follows:

| Variable | Fixed station membership |
|---|---|
| PRCP | USW00094728 Central Park; USW00014732 LaGuardia; USW00014734 Newark; USW00094789 JFK |
| TMAX | USW00094728 Central Park; USW00014732 LaGuardia; USW00014734 Newark; USW00094789 JFK |
| TMIN | USW00094728 Central Park; USW00014732 LaGuardia; USW00014734 Newark; USW00094789 JFK |
| SNOW | USW00094728 Central Park; USW00014732 LaGuardia; USW00014734 Newark; USW00094789 JFK |
| AWND | USW00014732 LaGuardia; USW00014734 Newark; USW00094789 JFK |

Central Park AWND is explicitly excluded from the final clean wind exposure because it fails the prespecified annual historical-completeness rule. Another station must not later be substituted in response to taxi-model results.

## Primary daily composite

The primary station aggregation is an **equally weighted arithmetic mean** in the variable's physical analysis unit.

For date `d`, variable `v`, fixed station set `S_v`, and clean derived station observation `x_svd`:

`weather_mean_dv = (1 / |S_v|) × sum(x_svd for s in S_v)`

The primary value is defined only when the strict station-availability rule below is satisfied.

There is:

- no distance weighting;
- no taxi-zone weighting;
- no taxi-outcome weighting;
- no adaptive station weighting; and
- no standardization before station aggregation.

The arithmetic mean is primary because the outcome is citywide daily Yellow Taxi behavior, equal weighting gives a transparent multi-site summary, and no defensible outcome-independent basis exists for unequal weights. Raw physical units remain interpretable. Historical thresholds will later be calculated from the same fixed composite definition, after threshold rules are separately prespecified.

## Robustness composite

The robustness station aggregation is the **median across the same fixed station membership**:

- PRCP, TMAX, TMIN, and SNOW: median of Central Park, LaGuardia, Newark, and JFK;
- AWND: median of LaGuardia, Newark, and JFK.

The robustness median follows the strict station-availability rule unless a separately labeled missingness sensitivity is being evaluated. It is not the primary exposure. Its purpose is to assess sensitivity to a localized or unusually discordant station measurement.

The mean and median must not later be selected between on the basis of taxi-model significance.

## Station availability and missingness

### Strict primary rule

For PRCP, TMAX, TMIN, and SNOW, all four fixed station observations are required. The weather characterization found complete 4/4 coverage on all 3,287 historical dates and all 366 dates in 2024. A changing-membership fallback is therefore unnecessary.

For AWND, all three eligible airport observations are required. The strict historical AWND composite is available on 3,285 of 3,287 dates. It must remain missing on:

- `2019-08-08`
- `2023-10-04`

On these dates, the strict primary series must not impute Newark, use Central Park AWND, or silently average only the two available airport stations.

All three eligible AWND stations are observed on all 366 dates in 2024.

### Prespecified missingness sensitivity

A separate AWND sensitivity series may use the arithmetic mean when at least two of the three eligible airport stations are observed. This robustness/missingness sensitivity recovers the two historical dates above. It must be explicitly labeled and must not silently replace the strict three-station primary AWND series.

No non-wind availability sensitivity is currently specified because all four fixed stations are complete throughout the required period.

## Units and derived processing

Original NOAA raw files remain unchanged. Conversion occurs only in derived processing.

| Variable | Derived analysis unit |
|---|---|
| PRCP | millimeters |
| AWND | meters per second |
| TMAX | degrees Celsius |
| TMIN | degrees Celsius |
| SNOW | millimeters |

Station values are converted to these units before aggregation, without standardization.

## Quality flags and trace observations

Quality-flagged observations must not silently count as clean observations. A quality-flagged value is unavailable for the clean composite and is handled by the applicable strict or sensitivity availability rule.

Trace status is preserved explicitly for PRCP and SNOW.

- A trace is not a measurable positive precipitation or snowfall amount.
- A trace must not be converted to an invented positive quantity.
- Trace metadata remains available for diagnostics.
- Numeric composite calculations follow NOAA's numeric observation while retaining trace status separately.
- No trace-imputation value is permitted.

## Time periods and calendar

- Historical reference period: `2015-01-01` through `2023-12-31` (3,287 calendar dates).
- Analysis year: `2024-01-01` through `2024-12-31` (366 calendar dates).

The final 2024 exposure dataset must contain exactly 366 calendar dates. Historical thresholds will later be derived only from 2015–2023. The 2024 analysis year must never be used to estimate its own extreme-weather thresholds.

## Weather-only rationale for Design 2

The station characterization showed extremely strong temperature agreement:

- TMAX Pearson correlations were approximately 0.984–0.995.
- TMIN Pearson correlations were approximately 0.986–0.995.

AWND correlations among the eligible airports were approximately 0.904–0.921. PRCP correlations were lower and more variable, approximately 0.774–0.947, consistent with meaningful spatial intermittency. In 2024, station pairs disagreed on measurable precipitation on approximately 14–23 dates. Individual-day four-station ranges reached 59.7 mm for PRCP and 106 mm for SNOW.

These weather-only findings show that a sole Central Park measurement can miss relevant spatial heterogeneity, particularly for precipitation and snow. At the same time, Central Park supplies valuable central-city, non-airport representation and has complete historical data for PRCP, TMAX, TMIN, and SNOW. Design 2 retains that contribution where eligible while using the three historically eligible airport stations for wind.

## Why alternative designs are not primary

### Design 1: three airport stations for every variable

Design 1 was not selected because it unnecessarily removes the only central-city, non-airport station even for variables where Central Park has excellent historical completeness.

### Design 3: Central Park for non-wind and an airport composite for AWND

Design 3 was not selected because the weather-only characterization showed meaningful spatial disagreement for precipitation and snow. A single-site non-wind exposure is consequently less representative of a citywide weather day.

### Taxi-zone spatial assignment

Zone-level station assignment was not selected as primary because the inferential unit is city-day and the principal demand outcome is citywide. It would add substantial geospatial assignment, weighting, and missingness complexity that is not necessary for the main research question.

## Mean-versus-median rationale

The 2024 candidate arithmetic-mean and median series were highly correlated:

| Variable | 2024 mean–median correlation |
|---|---:|
| PRCP | approximately 0.99828 |
| TMAX | approximately 0.99961 |
| TMIN | approximately 0.99970 |
| SNOW | approximately 0.99942 |
| AWND | approximately 0.98963 |

The arithmetic mean is primary because it preserves the contribution of every fixed spatial measurement location and is directly interpretable as an equally weighted multi-site daily exposure. The median is a robustness exposure because it is less sensitive to a localized anomalous or extreme station value.

## Fixed-design rule and amendments

After approval and commitment of this specification, station membership, primary aggregation, robustness aggregation, availability rules, units, and quality/trace handling must not change in response to later taxi-model results.

Any deviation must be either:

1. an explicitly labeled prespecified sensitivity already defined here; or
2. a transparent methodological amendment documented before examining the affected taxi-model result.

## Interpretation and limitation

The composite represents a **fixed multi-site proxy for daily New York City weather exposure**.

It does not represent:

- street-level weather at every taxi pickup;
- causal treatment assignment; or
- exact passenger-level exposure.

This limitation must be acknowledged in the final paper.

## Explicitly deferred decisions

This specification does not define or calculate:

- a PRCP extreme threshold;
- an AWND extreme threshold;
- a heat threshold;
- a cold threshold;
- a snow-event threshold;
- a continuous-weather transformation; or
- a nonlinear-weather term.

No percentile value is calculated here. Extreme-event and continuous-variable definitions belong to the next prespecification stage.

## Immutability confirmation

Creating this specification does not modify NOAA raw data, station candidate inventories, weather-characterization outputs, taxi data, taxi pipeline code or outputs, the original project notebook, the frozen taxi-cleaning specification, or the frozen tip-estimand decision.
