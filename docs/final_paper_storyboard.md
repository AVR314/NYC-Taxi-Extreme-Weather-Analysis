# Final Paper Storyboard: Extreme Weather and NYC Yellow Taxi Demand

## Status and boundary

This storyboard translates the frozen data, weather, and statistical results into a coherent article plan. It does not change a model, recompute an inferential result, draft the final paper, perform outside literature research, or create a final PDF. The required article order is preserved exactly: **Abstract, Introduction, Results, Methods, Discussion**. The official limit is eight pages.

## One-sentence paper claim

Across 366 NYC city-days in 2024, historically extreme rain, wind, and heat were associated with higher calendar-adjusted Yellow Taxi demand, with the clearest robustness for rain and wind; snow and cold estimates were too imprecise for strong conclusions, and secondary results suggest that rainy-day demand increases coincided with shorter trips, lower total amounts, and slightly higher card-tip ratios.

Use **association** language throughout. Never substitute *effect*, *impact*, *caused*, or *increased because of* when describing model estimates.

## Narrative arc

1. **Practical question.** Extreme weather can change both whether New Yorkers use taxis and the kinds of trips they take.
2. **Stage-1 puzzle.** The presentation found strong raw contrasts and mixed adjusted patterns using one Central Park station and a strict trip sample. That made spatial weather measurement, calendar confounding, repeated testing, and serial dependence central—not peripheral—statistical issues.
3. **Final design.** The final analysis keeps the same substantive question and binary-extreme framing but uses a validated 41.17-million-trip demand sample, multi-station exposures fixed from 2015-2023 weather, 366 city-days, prespecified calendar controls, HAC inference, and explicit BH families.
4. **Primary answer.** Rain (+7.13%), wind (+6.17%), and heat (+7.80%) have BH-significant positive adjusted demand associations. Snow (-4.48%) and cold (+2.61%) are not significant and have wide intervals; both have only nine event days.
5. **Strength of evidence.** The five weather terms are jointly associated with demand. Rain and wind are most stable across exposure and dependence checks. Heat is a primary positive association but is less robust than rain and wind.
6. **Trip-character interpretation.** On extreme-rain days, higher trip counts coexist with shorter average distance and lower average total amount; the card-tip ratio is modestly higher for rain and snow. These behavior results are secondary and do not explain causation.
7. **Responsible conclusion.** Results describe adjusted city-day associations in one year, not causal weather effects or individual rider responses.

## Stage 1 continuity without an audit-log narrative

### Keep from Stage 1

- The research question about demand and trip characteristics.
- The 2024 NYC TLC Yellow Taxi setting.
- Historically defined binary weather events rather than thresholds chosen from 2024 outcomes.
- The visual progression from seasonality and raw patterns to an adjusted regression.
- Month, weekday, and special-day adjustment.
- Nonparametric event/non-event comparisons as descriptive benchmarks.
- HAC-aware regression as the primary inferential direction.

### Fold improvements into the final story naturally

- State the final validated sample directly: 41,169,660 demand records and 366 days. Mention the exactly reproduced Stage-1 strict count of 39,119,562 only in a short reproducibility/decomposition paragraph.
- Introduce multi-station weather as the citywide exposure design, not as a list of notebook corrections. Central Park remains in non-wind composites; wind uses the three historically complete airports.
- Explain that 2015-2023 thresholds were frozen before 2024 inference. This protects the extreme-event definitions from outcome-driven selection.
- Present the ratio of summed card tips to summed card fares as the primary tip outcome. The unstable arithmetic mean of trip-level percentages is diagnostic only and need not be foregrounded.
- Explain BH correction by named scientific families and HAC inference by the daily time structure. Do not narrate software debugging or checkpoint history.
- Use the Stage-1 decomposition once: taxi-layer changes were small for point estimates, while the improved weather exposure accounts for the B-to-C point-estimate changes. Inference also differs because HAC reporting and BH-family definitions were corrected.

## COURSE CONCEPTS USED AND WHY THEY ARE RELEVANT

| Course concept | Role in this project | Reporting boundary |
|---|---|---|
| Statistical hypotheses `H0` / `HA` | Each primary two-sided test asks whether one adjusted weather coefficient equals zero; the joint null sets all five weather coefficients to zero. | State hypotheses for the confirmatory model, not for every diagnostic. |
| Two-sided testing, p-values, and significance level | Direction was not assumed in advance; nominal alpha/q is 0.05. | Report raw p-values and family-adjusted decisions without equating significance with scientific importance. |
| Confidence intervals | Pointwise 95% HAC intervals communicate plausible magnitudes and precision. | They are not simultaneous and are not BH-adjusted. |
| Type-I error and multiple testing | Five primary weather tests and 20 behavior tests create distinct multiplicity problems. | Use the frozen BH families; never mix control or diagnostic p-values into them. |
| A-priori versus post-hoc analysis | Cleaning, exposure, threshold, model, covariance, and hierarchy decisions were frozen before inference. | Sensitivity findings cannot replace the primary result because they look more favorable. |
| Benjamini-Hochberg correction | Controls the false discovery rate within each prespecified scientific family. | Primary, continuous, behavior, and interaction families remain separate. |
| Parametric multiple regression | Estimates weather associations after month, weekday, and special-day adjustment. | OLS point estimates are paired with HAC rather than naive covariance. |
| Nonparametric Mann-Whitney benchmark | Provides an unadjusted event/non-event distributional comparison without a normality assumption. | Descriptive only; it does not control calendar confounding or time dependence. |
| Effect sizes and rank-biserial correlation | Raw mean differences and rank-biserial correlation add magnitude/direction beyond p-values. | Do not describe Mann-Whitney as a pure median test without stronger assumptions. |
| Ordinary and adjusted R-squared | Summarize in-sample fit while accounting for model dimension. | They do not prove validity or determine the inferential hierarchy. |
| Correlations | Predictor correlations support descriptive multicollinearity review. | No new demand-correlation heatmap is added; unadjusted correlation is not the primary estimand. |
| Multicollinearity and VIF | VIF and condition diagnostics assess whether coefficients are destabilized by collinearity. | Maximum VIF is 2.08; no variable is removed by p-value. |
| Nonlinear relationships | Centered mean temperature and its square represent a prespecified non-monotonic continuous relationship. | The temperature concept is tested jointly with two degrees of freedom. |
| Regression interactions | Weather-by-weekend terms test exploratory effect modification. | Rain x Weekend alone is eligible; other cells are sparse, and none survives BH. |
| Robust joint Wald test | Tests the five weather coefficients jointly under the same HAC covariance as the primary model. | Call it a robust HAC Wald/F test, not a GLRT or ordinary F test. |
| Model diagnostics | Residual, heteroskedasticity, temporal-dependence, influence, VIF, and condition checks assess assumptions and uncertainty. | Diagnostics support HAC and caveats; they do not trigger post-hoc deletion. |
| Sensitivity and robustness | HAC lags, median weather, threshold grid, and block bootstrap assess stability. | HAC/Newey-West remains primary; bootstrap remains sensitivity only. |

MP/UMP tests, sequential Wald stopping, classification models, GLRT, and post-hoc observed power do not answer this research question and should not be added. Sparse snow/cold evidence is described through event counts, confidence-interval width, and low precision.

## Eight-page visual and space budget

| Component | Target space | Purpose |
|---|---:|---|
| Title + Abstract | 0.45 page | State question, design, central results, and noncausal conclusion. |
| Introduction | 1.10 pages | Motivation, concise literature context, gap, question, contribution. |
| Results | 2.55 pages | Descriptive pattern, primary model, robustness, secondary behavior. |
| Methods | 2.10 pages | Data, cleaning, exposures, model, multiplicity, diagnostics, robustness. |
| Discussion | 1.25 pages | Interpretation, uncertainty, limitations, implications, conclusion. |
| References + caption pressure | 0.55 page | Reserve space; shorten prose before shrinking figures. |

Recommended main-text visuals are Candidate A (primary adjusted forest), Candidate B (raw versus adjusted), and Candidate E (all behavior outcomes), plus compact Table 1 for data and exposure context. Candidate D is the first optional addition if layout permits. Candidate C and the full diagnostics belong in the repository. This keeps the paper focused and respects the frozen visual strategy of only one compact robustness or behavior display; because trip characteristics are part of the research question, Candidate E has priority over Candidate D.

---

# TITLE / AUTHORS

**Working title:** *Extreme Weather and NYC Yellow Taxi Activity: A Multi-Station City-Day Analysis of 2024*

Use the enrolled authors' names and course affiliation exactly as required by the submission portal. Avoid a causal title such as “The Effect of Weather.”

---

# Abstract

## Purpose

Deliver the entire paper in approximately 180-220 words without introducing methods or results not shown later.

## Planned paragraph structure

1. **Background/question:** Extreme weather may change both aggregate taxi demand and trip characteristics, but raw event-day comparisons can be confounded by calendar patterns and serial dependence.
2. **Data/design:** 41,169,660 validated 2024 Yellow Taxi records aggregated to 366 days; multi-station NOAA exposures; historical 2015-2023 thresholds; prespecified log-demand OLS with month, weekday, and special-day controls; HAC lag 7; BH correction across five primary weather hypotheses.
3. **Primary result:** Rain +7.13% (95% CI 2.09% to 12.42%), wind +6.17% (2.21% to 10.27%), and heat +7.80% (1.09% to 14.95%) are BH significant. Snow and cold are not; both are sparse/low-power. Joint robust Wald p=0.000213.
4. **Secondary/robustness result:** Rain and wind are most stable. Rain is associated with shorter distance, lower total amount, and a slightly higher card-tip ratio; snow-tip evidence is secondary and sparse.
5. **Conclusion:** Findings are adjusted city-day associations, not causal effects, and should be interpreted in light of one-year coverage and rare events.

## Keep out

- Stage-by-stage project history.
- Every sensitivity result.
- Raw p-values when BH decisions suffice.
- Software/package details.
- Claims about mechanisms, rider substitution, or policy benefits not tested here.

---

# I. INTRODUCTION

## Purpose

Move from the public-transportation question to a sharply defined statistical question and explain why the design must address seasonality, spatial exposure measurement, multiplicity, and time dependence.

## Paragraph storyboard

### Paragraph 1 — Motivation

Open with the operational and behavioral importance of knowing whether extreme rain, wind, snow, heat, and cold coincide with changes in Yellow Taxi demand and trip composition. Keep this practical and specific to citywide daily service.

### Paragraph 2 — Literature context placeholder

Later, after an explicitly approved literature-search phase, add a short review of studies on weather and urban mobility/taxi demand, emphasizing what outcomes, cities, time scales, and weather definitions they use. The current project materials contain no citable external literature, so do not invent claims or citations now.

### Paragraph 3 — Statistical gap

Explain why the problem is not answered by event-day averages alone:

- taxi demand has strong month and weekday structure;
- weather measurements differ across NYC-area stations;
- daily residuals are serially dependent and heteroskedastic;
- five weather questions create a multiplicity problem;
- snow and cold events are rare in a single year.

This paragraph should motivate the final analysis without describing an audit.

### Paragraph 4 — Research question and contributions

State the primary question: after controlling for month, weekday, and frozen special-calendar days, how is each historically defined extreme-weather event associated with daily Yellow Taxi demand? Then state two secondary questions: whether continuous weather dose changes the conclusion, and whether event days are associated with duration, distance, total amount, or the card-tip ratio.

End with three contributions:

1. outcome-independent, multi-station historical exposure definitions;
2. a reproducible city-day inferential design with HAC and BH correction;
3. a clear hierarchy separating confirmatory demand results from secondary behavior and exploratory interaction results.

## Evidence and visuals

- No results figure in the Introduction.
- A single sentence can preview that rain and wind provide the clearest evidence, but save numerical estimates for Results.

## Course concepts to name only where relevant

- multiple regression and categorical controls;
- confidence intervals and effect-size interpretation;
- multiple testing and Benjamini-Hochberg;
- autocorrelation and robust covariance;
- nonlinearity for continuous temperature;
- interaction terms as exploratory effect-modification questions.

Do not force GLRT, MP/UMP, chi-square, Levene, classification methods, or unrelated course topics into the paper.

---

# MAIN-PAPER HIERARCHY AND SPACE ALLOCATION

| Tier | Frozen role | Recommended Results space | Visual emphasis |
|---|---|---:|---|
| 1 | Confirmatory primary binary demand model and joint HAC Wald test | 40% | Candidate A is the visual anchor; Candidate B motivates adjustment. |
| 2 | Prespecified continuous-dose demand model | 8% | One concise paragraph; no main figure because no conceptual hypothesis survives BH. |
| 3 | Prespecified trip-behavior outcomes | 22% | Candidate E; retain null outcomes and correct units. |
| 4 | Robustness and sensitivity | 25% | Concise synthesis; Candidate D only if space permits. |
| 5 | Exploratory weekend interactions | 5% | Brief text only; no interaction figure. |

Tier numbers govern claims, not merely ordering. A lower-tier p-value cannot be promoted over a higher-tier result. Confirmatory evidence must receive the clearest typography, most prominent placement, and most complete numerical reporting.

---

# II. RESULTS

## Purpose

Tell the empirical story in the frozen hierarchy: descriptive context, confirmatory demand model, robustness, prespecified secondary analyses, and narrowly labeled exploratory findings.

## Subsection 1 — Study days, demand, and event timing

### Claims

- The primary dataset contains 41,169,660 trips aggregated to 366 unique dates.
- Primary events occur on 10 rain, 16 wind, 9 snow, 18 heat, and 9 cold days.
- Event days may overlap; four dates contain exactly two event types.
- The timeline shows substantial annual and weekly demand structure, motivating calendar controls.

### Evidence

- Table 1 for sample size, inferential unit, exposure design, and event counts.
- The exact event-date inventory remains in the frozen repository output; no additional timeline figure is needed within eight pages.
- Mention that the Stage-1 strict pipeline was reproduced exactly at 39,119,562 trips and 366 dates, but is a sensitivity sample rather than the final demand estimand.

### Language guardrail

Call this **descriptive**. The 14-day line is a visual smoother, not a model.

## Subsection 2 — Raw event-day contrasts

### Claims

- Unadjusted mean demand is higher on rain (+7.67%) and wind (+7.90%) days, lower on snow (-12.45%) and cold (-7.88%) days, and nearly unchanged on heat days (-1.03%).
- None of the five final multi-station Mann-Whitney comparisons survives its five-test BH correction.
- Raw comparisons do not account for season, weekday, special days, or temporal dependence.

### Presentation

Use Candidate B plus one compact paragraph. Its diamonds and circles must be described as different estimands. The full Mann-Whitney benchmark remains in the frozen repository output.

## Subsection 3 — Confirmatory adjusted demand model

### Claims

- Rain: +7.13%, 95% HAC CI 2.09% to 12.42%, BH q=0.0131.
- Wind: +6.17%, 95% HAC CI 2.21% to 10.27%, BH q=0.0105.
- Heat: +7.80%, 95% HAC CI 1.09% to 14.95%, BH q=0.0369.
- Snow: -4.48%, 95% HAC CI -17.13% to 10.10%, not BH significant.
- Cold: +2.61%, 95% HAC CI -4.08% to 9.76%, not BH significant.
- Joint five-weather robust Wald F(5,342)=4.958586, p=0.000213337.
- R-squared=0.629024; adjusted R-squared=0.604075.

### Interpretation

Say that historically extreme rain, wind, and heat are associated with higher demand after calendar adjustment. Do not say that weather caused more trips. Explicitly distinguish a non-significant estimate from evidence of no association, especially for sparse snow and cold.

### Evidence

- Candidate A is essential.
- Table 2 is the exact numerical companion; include it only if it does not duplicate the figure excessively.

## Subsection 4 — Robustness and model diagnostics

### Claims

- Rain remains BH significant across HAC lags and under the median exposure, but its 7-day block-bootstrap interval narrowly includes zero.
- Wind is positive and the most consistently robust primary association.
- Heat remains BH significant across HAC-lag choices but is not significant under the median composite and its 14-day bootstrap interval includes zero; describe it as less robust than rain/wind.
- Snow and cold remain imprecise across specifications.
- VIF values are low (maximum 2.08), so multicollinearity is not a material concern.
- Breusch-Pagan p=4.21e-10, Durbin-Watson=0.769, lag-1 residual ACF=0.610, and Ljung-Box tests are strongly significant. These support HAC inference and sensitivity analysis.
- Residual non-normality and influence flags are limitations; no date was removed.

### Evidence

- Candidate D if space permits; otherwise report the first four bullets in prose.
- Full residual, QQ, ACF, PACF, influence, and condition diagnostics stay repository-only.
- Avoid turning diagnostic p-values into another substantive hypothesis family.

## Subsection 5 — Continuous-dose secondary analysis

### Claims

- No conceptual hypothesis in the four-member continuous-dose BH family is significant.
- The temperature hypothesis is a joint two-degree-of-freedom test of centered mean temperature and its square.
- Continuous results therefore do not displace the primary historically extreme binary definitions.

### Presentation

One short paragraph. Keep the temperature curve in the repository unless a reviewer specifically requests it.

## Subsection 6 — Secondary trip behavior

### Claims

- Exactly four of 20 prespecified weather-by-behavior hypotheses survive BH correction.
- On extreme-rain days, average trip distance is 6.73% lower and average total amount is 2.78% lower.
- The primary card-tip ratio is 0.214 percentage points higher on extreme-rain days and 0.378 percentage points higher on snow days.
- Duration has no BH-significant weather association.
- The snow-tip association is secondary and based on only nine snow days.

### Evidence

- Candidate E is the preferred behavior display because it answers the trip-characteristics half of the research question and preserves all 20 estimates rather than hiding null results.

### Interpretation guardrail

Do not infer that rain makes individual passengers take shorter rides or tip more. The unit is the city-day, so compositional changes in trips, riders, supply, or destinations may contribute.

## Subsection 7 — Exploratory weekend interactions and Stage-1 decomposition

### Claims

- No weather-by-weekend interaction survives the exploratory five-test BH correction.
- Only Rain x Weekend met the prespecified eligibility standard for exploratory inference; the other four interactions are sparse.
- The Stage-1 A-to-B point-estimate changes from the taxi layer are small. The B-to-C changes isolate the improved weather exposure for point estimates. Inferential differences also reflect HAC reporting and BH-family changes.

### Presentation

Use one brief closing Results paragraph. Do not promote the unadjusted heat-weekend raw p-value or any lower-tier finding.

---

# CLAIM-EVIDENCE MATRIX

| Proposed future-paper claim | Status | Exact frozen evidence | Proposed display | Required caveat |
|---|---|---|---|---|
| The analysis contains 41,169,660 validated demand records on 366 city-days. | Descriptive design fact | `final_cleaning_attrition.json`: trip sum 41,169,660; `join_validation.json`: 366 one-to-one dates. | Table 1 | The inferential sample size is 366 days, not 41 million independent trips. |
| Primary event counts are rain 10, wind 16, snow 9, heat 18, cold 9. | Descriptive design fact | `final_weather_thresholds.json` primary 2024 event records. | Table 1; event n in Candidate A/B | Snow and cold are sparse/low-power. |
| Raw event-day contrasts differ from adjusted associations. | Descriptive benchmark | Raw mean differences: rain +7.673%, wind +7.896%, snow -12.446%, heat -1.033%, cold -7.882%; adjusted values below. | Candidate B | Raw and adjusted values are different estimands; raw values do not control confounding or dependence. |
| Extreme rain is associated with 7.13% higher daily demand. | Confirmatory | +7.1276%; pointwise 95% HAC CI 2.0880% to 12.4159%; raw p=0.005231; BH p=0.013079. | Candidate A; Table 2 | Observational association; 10 event days; 7-day bootstrap interval narrowly crosses zero. |
| Extreme wind is associated with 6.17% higher daily demand. | Confirmatory | +6.1655%; pointwise 95% HAC CI 2.2114% to 10.2725%; raw p=0.002093; BH p=0.010465. | Candidate A; Table 2 | Observational association; 16 event days. |
| Extreme heat is associated with 7.80% higher daily demand in the primary model. | Confirmatory | +7.7977%; pointwise 95% HAC CI 1.0890% to 14.9516%; raw p=0.022137; BH p=0.036894. | Candidate A; Table 2 | Less robust than rain/wind: median-composite and 14-day bootstrap evidence weakens. |
| Snow does not provide strong adjusted-demand evidence. | Confirmatory null decision | -4.4810%; pointwise 95% HAC CI -17.1309% to 10.0998%; BH p=0.526015. | Candidate A; Table 2 | Do not claim no association; only nine events and a wide interval. |
| Cold does not provide strong adjusted-demand evidence. | Confirmatory null decision | +2.6065%; pointwise 95% HAC CI -4.0780% to 9.7568%; BH p=0.526015. | Candidate A; Table 2 | Do not claim no association; only nine events and a wide interval. |
| The five weather coefficients are jointly associated with demand. | Confirmatory omnibus | Robust HAC Wald F(5,342)=4.958586; p=0.0002133365. | Candidate A caption/text | Joint rejection does not imply every weather coefficient is nonzero. |
| The primary model explains substantial in-sample daily variation. | Descriptive model fit | R-squared=0.629024; adjusted R-squared=0.604075. | Table 2 caption/text | Fit does not establish causality or correct specification. |
| Wind is the most consistently robust primary result. | Robustness | BH significant at all five HAC lags; median-composite BH p=0.01664; 7- and 14-day bootstrap intervals exclude zero. | Candidate D | Robustness strengthens confidence but does not create a new confirmatory family. |
| Rain is robust across HAC lag and median exposure but one bootstrap interval narrowly crosses zero. | Robustness | BH significant at all five HAC lags; median-composite BH p=0.01664; block-7 beta CI -0.000840 to 0.130622; block-14 beta CI 0.002586 to 0.131854. | Candidate D | Bootstrap is sensitivity only; primary HAC remains the decision basis. |
| Heat is less robust than rain and wind. | Robustness | BH significant at all HAC lags; median-composite BH p=0.24691; block-14 beta CI -0.004922 to 0.146265. | Candidate D | Do not erase the frozen primary BH-significant result. |
| No continuous-dose conceptual hypothesis survives BH correction. | Prespecified secondary | BH p: precipitation 0.2491, wind 0.1844, joint temperature 0.9505, snow 0.6165. | Brief text | Do not infer a general monotone dose response from binary extreme-day results. |
| Extreme rain is associated with shorter average trip distance. | Prespecified behavior | -6.7330%; 95% HAC CI -8.9198% to -4.4936%; BH p=3.3948e-7. | Candidate E | Secondary city-day association; not an individual-rider effect. |
| Extreme rain is associated with lower average total amount. | Prespecified behavior | -2.7798%; 95% HAC CI -4.4698% to -1.0599%; BH p=0.011375. | Candidate E | Secondary city-day association; composition and supply may contribute. |
| Extreme rain is associated with a slightly higher card-tip ratio. | Prespecified behavior | +0.21407 percentage points; 95% HAC CI 0.10063 to 0.32751; BH p=0.002401. | Candidate E | Percentage points, not percent; no claim that the same riders tipped more. |
| Snow is associated with a higher card-tip ratio. | Prespecified behavior | +0.37796 percentage points; 95% HAC CI 0.10173 to 0.65419; BH p=0.037333. | Candidate E | Secondary and sparse/low-power with nine snow days. |
| No duration association survives the behavior-family BH correction. | Prespecified behavior null decision | All five duration BH p-values exceed 0.34. | Candidate E | A null decision is not proof of identical durations. |
| No weekend interaction survives BH correction. | Exploratory | All five exploratory interaction BH p-values exceed 0.13. | Brief text only | Only Rain x Weekend is eligible; the other four are sparse. |
| Weather measurement explains B-to-C point-estimate changes. | Decomposition/robustness | Frozen metadata: `point_estimate_attribution=weather_exposure_only`. | Candidate C | Inferential changes also reflect HAC and reporting changes; do not extend attribution to CIs/p-values. |

Every substantive sentence in the manuscript draft should map to one row above or be explicitly labeled background/context requiring an external citation.

---

# III. METHODS

## Purpose

Give enough information for an independent reader to understand and reproduce the city-day analysis while keeping implementation minutiae in GitHub documentation.

## Subsection 1 — Data sources and inferential unit

- NYC TLC Yellow Taxi monthly Parquet files, January-December 2024.
- NOAA/GHCN-Daily observations for 2015-2024.
- Taxi zone lookup as validation metadata, not an exposure or model variable.
- Inferential unit: 366 NYC city-days in 2024.
- Cite official TLC and NOAA source pages later from the documented repository provenance; no new URLs are researched in this phase.

## Subsection 2 — Taxi outcomes and cleaning

- Begin with 41,169,720 raw rows.
- Retain actual pickups in calendar 2024 and remove four exact duplicate excess rows, yielding 41,169,660 primary demand records.
- Do not impose duration, distance, payment, passenger, fare, or tip completeness on primary demand.
- Define outcome-specific eligible samples: duration `(0,180]` minutes; distance `(0,100]` miles; total amount `[0.01,500]` dollars.
- Primary tip outcome: `100 * sum(tip_amount) / sum(fare_amount)` among eligible card transactions with positive finite fare and nonnegative finite tip.
- Robust tip outcome: daily median trip-level card-tip percentage. Arithmetic mean of trip-level percentages is diagnostic only.
- Aggregate all outcomes by pickup date with outcome-specific denominators.

## Subsection 3 — Weather exposure construction

- PRCP, TMAX, TMIN, SNOW: equal-weight mean of Central Park, LaGuardia, Newark, JFK, requiring all four.
- AWND: equal-weight mean of LaGuardia, Newark, JFK, requiring all three; Central Park wind is excluded because historical completeness failed.
- Median across the same fixed station membership is robustness.
- Historical period is 2015-2023 only; 2024 never determines a threshold.
- Rain: wet-day PRCP mean-composite Q95; wind: AWND Q95; heat: TMAX Q95; cold: TMIN Q05; snow: SNOW >0 mm.
- Quantiles use NumPy's linear convention.
- Report thresholds and 2024 event counts in Table 1.

## Subsection 4 — Descriptive and nonparametric analysis

- Report event/non-event mean and median daily trips.
- Use Mann-Whitney U as the prespecified unadjusted descriptive benchmark and rank-biserial correlation as its effect size.
- Apply BH across those five comparisons.
- Emphasize that this benchmark does not adjust confounding or time dependence and does not replace the primary model.

## Subsection 5 — Primary regression and inference

Specify the frozen model in display form:

`log(daily_trips) ~ extreme_rain + extreme_wind + snow_day + extreme_heat + extreme_cold + categorical month + categorical weekday + is_calendar_special_day`

- OLS point estimates.
- HAC covariance with maximum lag 7, Bartlett kernel, finite-sample correction, and `use_t=True`.
- Exact percentage interpretation `100 * (exp(beta) - 1)`.
- Pointwise 95% HAC confidence intervals.
- One primary BH family containing exactly five weather coefficient p-values.
- Robust HAC Wald/F omnibus test of all five weather coefficients jointly equal to zero.
- Report R-squared and adjusted R-squared as descriptive model fit, not model-selection criteria.

## Subsection 6 — Secondary and exploratory models

- Continuous model: precipitation per 10 mm, wind per 1 m/s, centered mean temperature plus its square, and snow day; four conceptual BH tests, with temperature tested jointly.
- Behavior models: log average duration, log average distance, log average total amount, and the raw percentage card-tip ratio; one 20-test BH family.
- Weekend interactions: five separate models and one exploratory five-test BH family. Rain x Weekend is eligible; the other four are sparse.
- No weather-by-special-day interactions.

## Subsection 7 — Diagnostics and robustness

- VIF and condition diagnostics for multicollinearity.
- Residual-vs-fitted, Jarque-Bera/shape summaries, and RESET-style functional-form diagnostics as prespecified.
- Breusch-Pagan for heteroskedasticity.
- Durbin-Watson, residual ACF/PACF, and Ljung-Box at lags 7, 14, 21 for temporal dependence.
- Leverage, Cook's distance, and studentized residual flags for descriptive review only; no automatic deletion.
- HAC lags 1, 3, 7, 14, 21; median weather composite; frozen threshold grid; circular moving-block residual bootstrap with 7- and 14-day blocks and 2,000 replications.

## Subsection 8 — Reproducibility

- State that raw-file provenance, hashes, validation reports, frozen specifications, analysis code, tests, and a manifest of all 39 frozen statistical outputs are version-controlled or documented in the repository.
- Do not place Git commit chronology in the article body. Provide the repository link and data-availability statement when the publication repository is ready.

---

# IV. DISCUSSION

## Purpose

Interpret magnitude and uncertainty, connect the findings back to the practical question, and be explicit about what the design cannot establish.

## Paragraph storyboard

### Paragraph 1 — Principal finding

Rain and wind show positive adjusted demand associations of roughly 6-7% and the strongest robustness. Heat is also positive in the primary model but is more sensitive to exposure aggregation and bootstrap assumptions. This is the paper's headline—not the isolated smallest p-value.

### Paragraph 2 — Why raw and adjusted patterns differ

Use the heat contrast to explain the role of calendar adjustment: the raw heat-day mean is approximately flat, whereas the adjusted estimate is positive after month, weekday, and special-day control. Frame this as confounding control, not a proof of the correct mechanism.

### Paragraph 3 — Trip characteristics

Rainy extreme days combine higher daily trip counts with shorter average distance and lower average total amount. The slightly higher tip ratio is small in absolute percentage-point terms. These results suggest a change in the composition of daily taxi activity, but they do not identify individual behavior or supply response.

### Paragraph 4 — Uncertainty and robustness

Emphasize wind's consistency, rain's mostly consistent evidence with one bootstrap interval narrowly crossing zero, and heat's weaker robustness. Treat snow and cold as inconclusive because there are only nine events and intervals are wide. A non-significant result is not evidence of no association.

### Paragraph 5 — Limitations

List only limitations that materially affect interpretation:

- observational one-year design and residual confounding;
- inferential precision comes from 366 city-days, not 41 million independent trips;
- citywide station composites approximate heterogeneous street-level weather;
- rare event counts and overlap;
- serial dependence, heteroskedasticity, and non-normal residuals despite robust inference;
- influential dates exist but were not removed post hoc;
- demand records reflect both passenger demand and taxi supply/availability;
- behavior outcomes are daily aggregates and may reflect composition;
- no continuous conceptual hypothesis survives BH, so binary event findings should not be generalized to a simple linear dose response;
- HAC/Newey-West is primary inference and the block bootstrap is sensitivity only;
- no borough/zone-specific or lagged/distributed weather response;
- no causal identification strategy;
- external validity is limited to NYC Yellow Taxis in 2024.

### Paragraph 6 — Conclusion and next step

Conclude that extreme weather is associated with meaningful changes in daily Yellow Taxi activity, especially for rain and wind, while trip-character results show that more trips do not necessarily mean longer or higher-value trips. Future work should add multiple years, spatially resolved demand/exposure, and explicitly designed lag or causal analyses—not post hoc changes to the frozen 2024 model.

## Claims to avoid

- Weather *caused* ridership to rise.
- Rain made the same riders tip more.
- Snow or cold has no association.
- Heat is equally robust to rain and wind.
- BH significance proves practical importance.
- R-squared establishes model validity.
- HAC solves all residual misspecification.

---

# REFERENCES

Reserve approximately half a page within the eight-page cap. References will include the later approved peer-reviewed literature review, official NYC TLC and NOAA data documentation, and any statistical software/method references required by the course style. Do not cite the successful example paper, Stage-1 presentation, course notebooks, or frozen internal reports as external scientific evidence. Use one consistent English citation style and ensure every in-text claim has a matching reference.

---

# Final-paper versus repository-only inventory

## Essential main-paper material

- Candidate A: primary adjusted forest plot.
- Candidate B: raw versus adjusted comparison, with the estimand difference explicit.
- Candidate E: all 20 secondary behavior associations on compatible scales.
- Table 1: data and exposure summary.
- Exact five primary estimates, CIs, raw p-values, and BH p-values, whether in Table 2 or adjacent text.
- Joint robust Wald result and R-squared/adjusted R-squared.
- One concise robustness paragraph.
- Sparse/low-power labels for snow and cold.

## Optional main-paper material

- Candidate D if the layout can accommodate a fourth substantive display.
- Candidate C only if methodological continuity is judged more important than space for substantive interpretation.
- Continuous-model null result in one sentence or short paragraph.

## Repository-only support

- Candidate C when omitted from the paper, plus the full diagnostic image suite.
- Candidate D when omitted from the paper.
- Full HAC-lag, threshold-grid, bootstrap, median-composite, and interaction tables.
- All non-significant behavior coefficients.
- Predictor correlation matrix and VIF table.
- Influence-date listing.
- Full station eligibility and weather characterization reports.
- Validation manifests, hash inventories, and pipeline attrition details.
- The original arithmetic mean of trip-level card-tip percentages, labeled diagnostic only.

# EDA / CORRELATION RECOMMENDATION

Do **not** allocate main-paper space to a continuous weather-demand correlation heatmap. It would be unadjusted, would largely repeat Candidate B's raw-versus-adjusted lesson, and the frozen outputs do not contain the requested weather-plus-demand matrix. Computing it solely for presentation would add a post-freeze descriptive statistic. The existing frozen predictor-correlation matrix remains useful in the repository alongside VIF as a multicollinearity diagnostic.

# LITERATURE-REVIEW SEARCH PLAN

The next approved literature phase should answer five narrow questions using peer-reviewed or authoritative sources:

1. **Weather and urban mobility:** How have daily precipitation, wind, snow, and temperature been associated with transit, taxi, or ride-hailing demand, and at what spatial/temporal scale?
2. **Rain and for-hire vehicles:** Do prior taxi/ride-hailing studies report substitution from walking, cycling, transit, or private vehicles during rain, and do they distinguish demand from supply/availability?
3. **Extreme temperature and snow:** What mechanisms and nonlinear patterns are documented for hot, cold, and snowy days, and how often are rare-event uncertainty and seasonal confounding handled explicitly?
4. **Urban weather measurement:** What evidence supports multi-station composites, station representativeness, or spatial exposure assignment in heterogeneous cities?
5. **Time dependence in transportation demand:** Which covariance, time-series, or block-bootstrap approaches are commonly used for serially correlated daily mobility outcomes?

For each source, record city, years, mobility mode, inferential unit, weather definition, adjustment variables, dependence treatment, effect scale, and causal/associational language. The literature review should compare designs rather than collect isolated claims. Do not use course-reference datasets or example-paper conclusions as scientific literature.

# Statistical terminology checklist

Use consistently:

- **city-day** as the inferential unit;
- **daily trips** as the primary demand outcome;
- **historically defined extreme-weather day**;
- **adjusted association**;
- **pointwise 95% HAC confidence interval**;
- **raw p-value** and **BH-adjusted p-value**;
- **BH significant at q=0.05**;
- **robust HAC Wald/F test** for the five-term omnibus test;
- **sparse/low-power** for snow and cold;
- **secondary**, **robustness**, and **exploratory** exactly as frozen;
- **percentage points** for the tip-ratio outcome and **percent** for log-transformed outcomes.

Avoid calling the omnibus test a GLRT or ordinary F test. Avoid describing pointwise confidence intervals as simultaneous or BH-adjusted. Avoid treating a Mann-Whitney result as a median test without distributional qualifications.

# Caption and source-traceability rule

Every candidate figure and table has a publication-style caption and an entry in `reports/final_paper/figure_candidates/source_manifest.json`. The manifest records exact frozen source files, source columns, their SHA-256 hashes, presentation-only transformations, output hashes, the frozen results commit, and the canonical statistical-output manifest hash. No candidate uses course-reference datasets or example-paper results.
